# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the web scorecard: copy tool/ and write the criteria data it reads.

    python scripts/build_web.py [--out site] [--public]

--public builds the self-assessment site for vendors and the public: no edit or change-request links,
no validator's guide, no team, certificate or verify pages, and the System Profile of ACHIEVE
(criteria/profile-public.yaml) instead of the evaluation profile.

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
from common import (ACHIEVE_VERIFY_URL, SHOW_LICENSE_NOTICE, CODE_LICENSE, CONTENT_LICENSE, CREDIT, OWNER, ROOT, SHEETS_FILE, TITLE, _git, active,
                    active_subs, load_criteria, load_scoring, load_sheets, load_testdata, load_yaml, retired_list, version_info, yaml_lines)


def report_text() -> dict:
    """Background and scope paragraphs of the printed report (criteria/report.yaml)."""
    return {k: v.strip() for k, v in load_yaml(ROOT / "criteria" / "report.yaml").items()}


CRITERION_FIELDS = ("title", "section", "critical", "weight", "scoring", "validation_role", "evidence",
                    "developer_guide", "validator_guide", "traces", "terms")


def criterion_src(c: dict) -> dict:
    """Source file of a criterion and the lines of each field and sub-item, for the edit links."""
    lines = yaml_lines(ROOT / c["_file"])
    subs = {sb["id"]: lines.get(("sub_items", i)) for i, sb in enumerate(c.get("sub_items") or [])}
    return {"p": c["_file"].replace("\\", "/"), "l": lines.get(()),
            "f": {f: lines[(f,)] for f in CRITERION_FIELDS if (f,) in lines}, "s": {k: v for k, v in subs.items() if v}}


PROFILE_FILE = "criteria/profile.yaml"
PUBLIC_PROFILE_FILE = "criteria/profile-public.yaml"   # ACHIEVE's System Profile, Parts A to D
SEAL_FILE = "img/doh-seal.png"   # the letterhead seal of the printed report (supplied by the DOH, not written by this tool)


def profile_form(path: str = PROFILE_FILE) -> dict:
    """The System Profile form, with the lines of the page, each section and each field, for the edit links."""
    doc, lines = load_yaml(ROOT / path), yaml_lines(ROOT / path)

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
            "src": {"p": path, "l": lines.get(()), "f": parts((), ("title", "intro"))}}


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


PUBLIC_DROP = ("validator_guide",)   # criterion fields for the Regional Validation Team only


def export(out: Path, public: bool = False) -> Path:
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
                 "show_license": SHOW_LICENSE_NOTICE, "verify_url": ACHIEVE_VERIFY_URL,
                 "seal_url": SEAL_FILE if (ROOT / "tool" / SEAL_FILE).is_file() else ""},
        "report": report_text(),
        "scoring": scoring,
        "profile": profile_form(PUBLIC_PROFILE_FILE if public else PROFILE_FILE),
        "sheets": [
            {
                "key": s["key"], "tab": s["tab"], "title": s["title"], "intro": s["intro"], "note": s.get("note") or "",
                "threshold": scoring["thresholds"][s["key"]],
                "src": {"p": "criteria/sheets.yaml", "l": sheet_lines.get(("sheets", i)),
                        "f": {f: sheet_lines[("sheets", i, f)] for f in ("title", "intro") if ("sheets", i, f) in sheet_lines},
                        "threshold": {"p": "scoring.yaml", "l": scoring_lines.get(("thresholds", s["key"]))}},
                "criteria": [
                    {k: v for k, v in c.items() if not k.startswith("_") and k not in ("status",) and not (public and k in PUBLIC_DROP)}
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
    if public:
        # No repository address: every edit, "show the lines" and change-request link is left out.
        data["meta"].update(public=True, repository="", verify_url="")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "tool", out, ignore=shutil.ignore_patterns("landing.html"))
    stamp_assets(out, data["meta"])
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "reference.json").write_text(json.dumps(build_reference(public=public), ensure_ascii=False), encoding="utf-8")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "site")
    ap.add_argument("--public", action="store_true", help="build the public self-assessment site")
    args = ap.parse_args()
    print(f"Wrote {'public self-assessment site' if args.public else 'web scorecard'} to {export(args.out, args.public)}")


if __name__ == "__main__":
    main()
