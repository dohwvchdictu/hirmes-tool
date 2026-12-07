# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""Write ig/index.json: the profiles, element IDs, ValueSets, identifier systems and requirement keys of the IG versions pinned in
dependencies.yaml. check.py reads the index, so the trace check runs without network access.

    python scripts/ig_index.py                          # download the pinned packages
    python scripts/ig_index.py --package ph_core=core.tgz --package pheref=eref.tgz

A package is used only when its SHA-256 matches package_sha256 in dependencies.yaml (the build
servers publish CI builds, which change when the IG is rebuilt).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
import tarfile
import urllib.request

from common import ROOT, load_yaml

DEPENDENCIES = ROOT / "dependencies.yaml"
INDEX = ROOT / "ig" / "index.json"
RAW = "https://raw.githubusercontent.com/{repo}/{commit}/{path}"


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()


def profiles(tgz: bytes) -> tuple[dict, dict, list, dict]:
    """package.json, {canonical: {"id", "type", "kind", "elements": [element IDs of the snapshot]}},
    the canonical URLs of the ValueSets, and {identifier slice element ID: fixed system URI}."""
    out, meta, valuesets, systems = {}, {}, [], {}
    with tarfile.open(fileobj=io.BytesIO(tgz), mode="r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile() or "/" not in m.name or m.name.count("/") != 1:
                continue
            name = m.name.split("/", 1)[1]
            if name == "package.json":
                meta = json.load(tar.extractfile(m))
            elif name.startswith("ValueSet-") and name.endswith(".json"):
                valuesets.append(json.load(tar.extractfile(m))["url"])
            elif name.startswith("StructureDefinition-") and name.endswith(".json"):
                sd = json.load(tar.extractfile(m))
                elements = sd.get("snapshot", {}).get("element", [])
                out[sd["url"]] = {"id": sd["id"], "type": sd["type"], "kind": sd["kind"], "elements": [e["id"] for e in elements]}
                for e in elements:
                    uri = e.get("fixedUri") or e.get("patternUri")
                    if uri and e["id"].endswith(".system") and ".identifier" in e["id"]:
                        systems.setdefault(e["id"].removesuffix(".system"), uri)
    return meta, dict(sorted(out.items())), sorted(set(valuesets)), dict(sorted(systems.items()))


def requirements(dep: dict) -> dict:
    """{REF-n or BREF-n: {"data_element", "fhir_element"}} from the data dictionary at the pinned commit (forward and back-referral rows)."""
    repo = dep["repository"].removeprefix("https://github.com/")
    text = fetch(RAW.format(repo=repo, commit=dep["git_commit"], path=dep["requirements"])).decode("utf-8-sig")
    out = {}
    for row in csv.DictReader(io.StringIO(text)):
        key = (row.get("Element ID") or "").strip()
        if key.startswith(("REF-", "BREF-")):
            out[key] = {"data_element": row["Data Element"].strip(),
                        "fhir_element": " ".join(row["[FINAL] FHIR Element (R4)"].split())}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", action="append", default=[], metavar="KEY=FILE",
                    help="use a downloaded package.tgz instead of package_url (KEY as in dependencies.yaml)")
    args = ap.parse_args()
    local = dict(p.split("=", 1) for p in args.package)
    deps = load_yaml(DEPENDENCIES)["igs"]
    index = {"generated_from": "dependencies.yaml", "igs": {}}
    for key, dep in deps.items():
        tgz = open(local[key], "rb").read() if key in local else fetch(dep["package_url"])
        digest = hashlib.sha256(tgz).hexdigest()
        if digest != dep["package_sha256"]:
            sys.exit(f"{key}: package SHA-256 is {digest}, dependencies.yaml pins {dep['package_sha256']}. "
                     "The build changed: check it is the pinned commit, then update package_sha256.")
        meta, profs, valuesets, systems = profiles(tgz)
        for k, want in (("name", dep["package_id"]), ("version", dep["version"]), ("canonical", dep["canonical"])):
            if meta.get(k) != want:
                sys.exit(f"{key}: package.json {k} is {meta.get(k)!r}, dependencies.yaml pins {want!r}")
        entry = {k: dep[k] for k in ("package_id", "version", "canonical", "git_commit", "package_sha256")}
        entry["package_date"] = meta.get("date")
        entry["profiles"] = profs
        entry["valuesets"] = valuesets
        entry["identifier_systems"] = systems
        if dep.get("requirements"):
            entry["requirements"] = requirements(dep)
        index["igs"][key] = entry
    INDEX.parent.mkdir(exist_ok=True)
    INDEX.write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    n = sum(len(i["profiles"]) for i in index["igs"].values())
    print(f"Wrote {INDEX.relative_to(ROOT)}: {n} StructureDefinitions, "
          f"{sum(len(i.get('requirements', {})) for i in index['igs'].values())} requirement keys")


if __name__ == "__main__":
    main()
