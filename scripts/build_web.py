# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the web scorecard: copy tool/ and write the criteria data it reads.

    python scripts/build_web.py [--out site]

Open site/index.html through a local web server to try it, e.g.:
    python -m http.server -d site 8000
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from pathlib import Path

from build_reference import build_reference
from build_xlsx import retired_list
from common import (CERTIFICATE_FILE, ISSUED_FILE, SHOW_LICENSE_NOTICE, CODE_LICENSE, CONTENT_LICENSE, CREDIT, OWNER, ROOT, SHEETS_FILE, TEMPLATE_XLSX, TITLE, _git, active,
                    active_subs, load_criteria, load_scoring, load_sheets, load_testdata, load_yaml, version_info, workbook_name, yaml_lines)


def report_text() -> dict:
    """Background and scope paragraphs of the printed report, kept in the workbook template."""
    import warnings
    import openpyxl
    warnings.filterwarnings("ignore")
    ws = openpyxl.load_workbook(TEMPLATE_XLSX)["Printed Evaluation Report"]
    out = {}
    for r in range(1, 40):
        v = ws.cell(r, 1).value
        if v in ("Background", "Scope and Coverage"):
            out["background" if v == "Background" else "scope"] = str(ws.cell(r + 1, 1).value or "").replace("\r\n", "\n")
    return out


CRITERION_FIELDS = ("title", "section", "critical", "weight", "scoring", "validation_role", "evidence",
                    "developer_guide", "validator_guide", "traces", "terms")


def criterion_src(c: dict) -> dict:
    """Source file of a criterion and the lines of each field and sub-item, for the edit links."""
    lines = yaml_lines(ROOT / c["_file"])
    subs = {sb["id"]: lines.get(("sub_items", i)) for i, sb in enumerate(c.get("sub_items") or [])}
    return {"p": c["_file"].replace("\\", "/"), "l": lines.get(()),
            "f": {f: lines[(f,)] for f in CRITERION_FIELDS if (f,) in lines}, "s": {k: v for k, v in subs.items() if v}}


PROFILE_FILE = "criteria/profile.yaml"


def profile_form() -> dict:
    """The System Profile form, with the lines of the page, each section and each field, for the edit links."""
    doc, lines = load_yaml(ROOT / PROFILE_FILE), yaml_lines(ROOT / PROFILE_FILE)

    def parts(key: tuple, names: tuple) -> dict:
        return {n: lines[key + (n,)] for n in names if key + (n,) in lines}

    sections = []
    for i, s in enumerate(doc["sections"]):
        key = ("sections", i)
        fields = [f | {"src": {"l": lines.get(key + ("fields", j)), "f": parts(key + ("fields", j), ("label", "help", "options", "placeholder"))}}
                  for j, f in enumerate(s["fields"])]
        team = None
        if s.get("team"):
            t, tk = s["team"], key + ("team",)
            team = {"help": t.get("help") or "", "agencies": t["agencies"], "sign_off": t["sign_off"],
                    "roles": [r | {"src": {"l": lines.get(tk + ("roles", j)), "f": parts(tk + ("roles", j), ("label", "help", "sign_as"))}}
                              for j, r in enumerate(t["roles"])],
                    "src": {"l": lines.get(tk), "f": parts(tk, ("help", "agencies", "sign_off"))}}
        sections.append({"title": s["title"], "note": s.get("note") or "", "team": team,
                         "fields": fields, "src": {"l": lines.get(key), "f": parts(key, ("title", "note"))}})
    return {"title": doc["title"], "intro": doc.get("intro") or "", "sections": sections,
            "src": {"p": PROFILE_FILE, "l": lines.get(()), "f": parts((), ("title", "intro"))}}


def certificate_form() -> dict:
    """Certificate wording and settings, with the line of each part for the edit links. The seal and
    the further logos print only when their files are present in tool/ (they are supplied by the DOH,
    not written by this tool)."""
    doc, lines = load_yaml(CERTIFICATE_FILE), yaml_lines(CERTIFICATE_FILE)
    seal = doc.get("seal") or ""
    logos = [{"url": x["file"], "alt": x.get("alt") or "", "present": (ROOT / "tool" / x["file"]).is_file()} for x in doc.get("logos") or []]
    return doc | {"seal_url": seal if seal and (ROOT / "tool" / seal).is_file() else "", "logo_list": logos,
                  "src": {"p": CERTIFICATE_FILE.relative_to(ROOT).as_posix(), "l": lines.get(()),
                          "f": {k: lines[(k,)] for k in doc if (k,) in lines}}}


def _plain(v):
    """A register value as JSON: mappings and lists kept, counts and yes/no values kept as they are, the rest as text."""
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v if isinstance(v, (bool, int)) else str(v)


def issued_register() -> list[dict]:
    """Register of issued certificates, each entry with its lines (and the line of its status) for the edit links."""
    doc, lines = load_yaml(ISSUED_FILE) or {}, yaml_lines(ISSUED_FILE)
    return [{k: _plain(v) for k, v in e.items()}
            | {"src_l": lines.get(("certificates", i)), "src_status": lines.get(("certificates", i, "status"))}
            for i, e in enumerate(doc.get("certificates") or [])]


def testdata_export() -> dict:
    """The test-data rules as ACHIEVE reads them: each identifier kind with the system URI of its IG slice,
    and every section file without its retired scenarios and without the `_file` key."""
    td = load_testdata()
    index = json.loads((ROOT / "ig" / "index.json").read_text(encoding="utf-8"))["igs"]
    systems = {k: v for ig in index.values() for k, v in ig.get("identifier_systems", {}).items()}
    identifiers = {kind: {**k, **({"system": systems[k["slice"]]} if k.get("slice") else {})} for kind, k in td["identifiers"].items()}
    sections = {}
    for letter, doc in td["sections"].items():
        doc = {k: v for k, v in doc.items() if k != "_file"}
        if "scenarios" in doc:
            doc["scenarios"] = [s for s in doc["scenarios"] if s["status"] == "active"]
        sections[letter] = doc
    return {"schema": 1, "identifiers": identifiers, "sections": sections}


def stamp_assets(out: Path, meta: dict) -> None:
    """Make every build fetch its own scripts and styles.

    GitHub Pages lets browsers reuse files for up to 10 minutes and the header cannot be changed,
    so a fresh page could otherwise run with yesterday's app.js. Each script and stylesheet link
    gets "?v=<commit>", the page records its build, and version.json (always fetched without
    cache) lets an open page notice that a newer build was published.
    """
    build = (meta.get("sha") or meta.get("commit") or "")[:12] or meta["built_iso"]
    page = (out / "index.html").read_text(encoding="utf-8")
    page = re.sub(r'(<(?:script|link)[^>]+(?:src|href)=")([\w./-]+\.(?:js|css))(")', lambda m: f"{m.group(1)}{m.group(2)}?v={build}{m.group(3)}", page)
    page = page.replace('<meta charset="utf-8">', f'<meta charset="utf-8">\n  <meta name="build" content="{build}">', 1)
    (out / "index.html").write_text(page, encoding="utf-8")
    (out / "version.json").write_text(json.dumps({"build": build, "commit": meta.get("commit"), "built": meta["built"], "built_iso": meta["built_iso"]}), encoding="utf-8")


def export(out: Path) -> Path:
    info = version_info()
    sheets = load_sheets()
    criteria = load_criteria()
    scoring = load_scoring()
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    sheet_lines = yaml_lines(SHEETS_FILE)
    scoring_lines = yaml_lines(ROOT / "scoring.yaml")
    data = {
        "meta": {**info, "repository": f"https://github.com/{repo}" if repo else "", "owner": OWNER,
                 "content_license": CONTENT_LICENSE, "code_license": CODE_LICENSE, "credit": CREDIT, "title": TITLE,
                 "sha": os.environ.get("GITHUB_SHA") or _git("rev-parse", "HEAD") or "",
                 "default_branch": os.environ.get("DEFAULT_BRANCH") or "main",
                 "workbook": workbook_name(info), "show_license": SHOW_LICENSE_NOTICE},
        "report": report_text(),
        "scoring": scoring,
        "profile": profile_form(),
        "certificate": certificate_form(),
        "issued": issued_register(),
        "issued_src": {"p": ISSUED_FILE.relative_to(ROOT).as_posix(), "l": yaml_lines(ISSUED_FILE).get(("certificates",))},
        "sheets": [
            {
                "key": s["key"], "tab": s["tab"], "title": s["title"], "intro": s["intro"], "note": s.get("note") or "",
                "threshold": scoring["thresholds"][s["key"]],
                "src": {"p": "criteria/sheets.yaml", "l": sheet_lines.get(("sheets", i)),
                        "f": {f: sheet_lines[("sheets", i, f)] for f in ("title", "intro") if ("sheets", i, f) in sheet_lines},
                        "threshold": {"p": "scoring.yaml", "l": scoring_lines.get(("thresholds", s["key"]))}},
                "criteria": [
                    {k: v for k, v in c.items() if not k.startswith("_") and k not in ("status",)}
                    | {"sub_items": active_subs(c), "src": criterion_src(c)}
                    for c in active(criteria[s["key"]])
                ],
            }
            for i, s in enumerate(sheets)
        ],
        "retired": retired_list(criteria),
        "testdata": testdata_export(),
        "dependencies": load_yaml(ROOT / "dependencies.yaml"),
    }
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "tool", out, ignore=shutil.ignore_patterns("landing.html"))
    stamp_assets(out, data["meta"])
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "reference.json").write_text(json.dumps(build_reference(), ensure_ascii=False), encoding="utf-8")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "site")
    args = ap.parse_args()
    print(f"Wrote web scorecard to {export(args.out)}")


if __name__ == "__main__":
    main()
