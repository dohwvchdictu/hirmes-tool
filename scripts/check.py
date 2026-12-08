# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the repository content before anything is built.

    python scripts/check.py            # human-readable report, exit 1 on errors
    python scripts/check.py --counts   # also print the Count Register

Checks: schema of every file, unique and never-reused IDs, sub-item IDs belong to their
criterion, scoring type matches sub-items, sheet order lists, retired-ID links, register
links in traces, scoring policy completeness, FHIR traceability against the pinned IGs (dependencies.yaml).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

from common import (ROOT, active, active_subs, load_criteria, load_legacy_retired,
                    load_scoring, load_sheets, load_testdata, load_yaml)

errors: list[str] = []
warnings: list[str] = []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


def validator(name):
    return Draft202012Validator(json.loads((ROOT / "schema" / name).read_text(encoding="utf-8")))


def validate(v, data, where):
    for e in sorted(v.iter_errors(data), key=lambda e: list(e.path)):
        path = "/".join(str(p) for p in e.path) or "(file)"
        err(f"{where}: {path}: {e.message}")


def register_ids(name, key):
    path = ROOT / "registers" / name
    if not path.exists():
        return set()
    return {e[key] for e in load_yaml(path).get("entries", []) if e.get(key)}


def counts(criteria_by_sheet):
    rows = {}
    for key, items in criteria_by_sheet.items():
        act = active(items)
        subs = [s for c in act for s in active_subs(c)]
        rows[key] = {
            "criteria": len(act),
            "critical_criteria": sum(1 for c in act if c["critical"] == "yes"),
            "critical_sub_items": sum(1 for s in subs if s["critical"]),
            "sub_items": len(subs),
            "info_only": sum(1 for c in act if c["weight"] == 0),
            "scored_criteria": sum(1 for c in act if c["weight"] > 0),
        }
    return rows


def check_reference(err, warn):
    """Every `see` in registers/form-help.yaml and every `terms` entry of a criterion must name a
    glossary term (or one of its aliases), an abbreviation, a register ID or a criterion ID."""
    from build_reference import build_reference  # local import: needs Markdown

    ref = build_reference()
    known = {k.lower() for g in ref["glossary"] for k in g["keys"]}
    known |= {g["term"].lower() for g in ref["glossary"]}
    known |= {a["abbreviation"].lower() for a in ref["abbreviations"]}
    known |= {e["id"].lower() for r in ref["registers"] for e in r["entries"]}
    known |= {k.lower() for k in ref["criteria"]}
    terms = [g["term"].lower() for g in ref["glossary"]]

    def ok(name: str) -> bool:
        n = name.lower()
        return n in known or any(t.startswith(n) for t in terms)

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "see":
                    for x in v or []:
                        if not ok(str(x)):
                            err(f"registers/form-help.yaml: {path}.see '{x}' is not a glossary term, abbreviation or register ID")
                else:
                    walk(v, f"{path}.{k}" if path else str(k))
    walk(ref["help"], "")
    from build_reference import REGISTER_FILES
    used = [k for d in ref["docs"] for ch in d["chapters"] for k in ch["registers"]]
    for k in used:
        if k not in REGISTER_FILES:
            err(f"docs/reference-guide/reference-guide.md: unknown register marker '{k}' (known: {', '.join(REGISTER_FILES)})")
    for k in {k for k in used if used.count(k) > 1}:
        err(f"docs/reference-guide/reference-guide.md: register '{k}' is inserted more than once")
    for items in load_criteria().values():
        for c in active(items):
            for x in c.get("terms") or []:
                if not ok(str(x)):
                    err(f"criteria/{c['id']}: terms '{x}' is not a glossary term, abbreviation or register ID")


# Sheets that test FHIR content: every critical criterion in them needs a TR- entry
FHIR_SHEETS = ("L2B", "L2C")


def check_trace(criteria, err):
    """Every TR- entry resolves in the IG versions pinned in dependencies.yaml (through ig/index.json),
    cites only active criteria, and every critical FHIR criterion has at least one TR- entry."""
    from build_reference import CRIT_ID  # same criterion-ID pattern as the register pages

    deps = load_yaml(ROOT / "dependencies.yaml")["igs"]
    index_path = ROOT / "ig" / "index.json"
    if not index_path.exists():
        err("ig/index.json is missing: run python scripts/ig_index.py")
        return
    index = json.loads(index_path.read_text(encoding="utf-8"))["igs"]
    for key, dep in deps.items():
        got = index.get(key, {})
        for k in ("package_id", "version", "canonical", "git_commit", "package_sha256"):
            if got.get(k) != dep.get(k):
                err(f"ig/index.json: {key} {k} is {got.get(k)!r}, dependencies.yaml pins {dep.get(k)!r}; "
                    "run python scripts/ig_index.py")
    profiles = {url: p for ig in index.values() for url, p in ig["profiles"].items()}
    reqs = {k for ig in index.values() for k in ig.get("requirements", {})}
    pins = ", ".join(f"{d['package_id']} {d['version']}" for d in deps.values())

    # criterion and sub-item IDs -> (criterion, sub-item or None)
    cindex = {}
    for items in criteria.values():
        for c in items:
            cindex[c["id"]] = (c, None)
            for s in c.get("sub_items") or []:
                cindex[s["id"]] = (c, s)
    ind = register_ids("indicators.yaml", "id")

    doc = load_yaml(ROOT / "registers" / "traceability.yaml")
    covered = set()
    for e in doc.get("entries", []):
        where = f"registers/traceability.yaml: {e.get('id')}"
        t = e.get("ig_trace")
        if not t:
            err(f"{where}: no ig_trace (set status unmapped with a reason when the IG has no match)")
        else:
            for r in t.get("requirements") or []:
                if r not in reqs:
                    err(f"{where}: requirement {r} is not in the PHeReF data dictionary ({pins})")
            for tg in t.get("targets") or []:
                p = profiles.get(tg.get("profile"))
                if not p:
                    err(f"{where}: profile {tg.get('profile')} does not exist in {pins}")
                    continue
                for el in tg.get("elements") or []:
                    if el not in p["elements"]:
                        err(f"{where}: element {el} does not exist in profile {p['id']} ({pins})")
        cites = CRIT_ID.findall(e.get("criteria") or "")
        for x in re.findall(r"\bIND-\d+\b", e.get("criteria") or ""):
            if ind and x not in ind:
                err(f"{where}: cites {x}, which is not in registers/indicators.yaml")
        for x in cites:
            if x not in cindex:
                err(f"{where}: cites {x}, which is not a criterion or sub-item")
                continue
            c, s = cindex[x]
            gone = c if c.get("status", "active") != "active" else s if s and s.get("status", "active") != "active" else None
            if gone:
                err(f"{where}: cites {x}, but {gone['id']} is {gone['status']} (retired in {gone.get('retired_in')})")
            else:
                covered.add(c["id"])
    exempt = {x["id"] for x in doc.get("coverage_exempt") or []}
    for x in sorted(exempt):
        if x not in cindex:
            err(f"registers/traceability.yaml: coverage_exempt names {x}, which is not a criterion")
    for key in FHIR_SHEETS:
        for c in active(criteria.get(key, [])):
            if c["critical"] != "no" and c["id"] not in covered | exempt:
                err(f"criteria/{key}/{c['id']}.yaml: critical FHIR criterion has no TR- entry in registers/traceability.yaml "
                    "(cite it in an entry's criteria, or list it under coverage_exempt with a reason)")


# System Profile keys that tool/app.js reads by name (Summary, Printed Report, file name)
PROFILE_KEYS_USED = ("application_no", "date_received", "vendor", "system_name", "version", "category", "deployment",
                     "evaluation_type", "technical_lead", "administrator", "office", "test_dates",
                     "ph_core", "pheref", "terminology", "certificate_no", "certificate_date", "valid_until", "conditions",
                     "signatory", "signatory_name", "fhir_release")


KIT_RANGE = re.compile(r"^>=([0-9]+(?:\.[0-9]+){0,2}),<([0-9]+(?:\.[0-9]+){0,2})$")
KIT_TEST_ID = r"^[a-z0-9][a-z0-9_.-]*$"


def effective_mode(c: dict, s: dict | None = None) -> str | None:
    """The evidence mode of a sub-item: its own mode_default, else the mode of its criterion."""
    return ((s or {}).get("automation") or {}).get("mode_default") or (c.get("automation") or {}).get("mode_default")


def check_automation(criteria: dict, err) -> None:
    """Rules A1 to A5 of the automation block (A6, no other key, is in criterion.schema.json).
    Messages start with the ID of the criterion or sub-item."""
    for items in criteria.values():
        for c in active(items):
            cid, auto = c["id"], c.get("automation") or {}
            if not auto.get("mode_default"):
                err(f"{cid}: automation.mode_default is missing")
            kv = auto.get("kit_version")
            if kv is not None:
                m = KIT_RANGE.match(kv)
                if not m:
                    err(f"{cid}: kit_version {kv} is not a range like >=0.3,<0.4")
                elif [int(x) for x in m[1].split(".")] >= [int(x) for x in m[2].split(".")]:
                    err(f"{cid}: kit_version {kv} has a lower bound that is not below the upper bound")
            subs = active_subs(c)
            if subs and auto.get("kit_tests"):
                err(f"{cid}: kit_tests belongs on a sub-item, because the criterion has sub-items")
            names = []
            for u in subs or [c]:
                uid, mode = u["id"], effective_mode(c, u if subs else None)
                tests = (u.get("automation") or {}).get("kit_tests") or []
                names += tests
                if tests and kv is None:
                    err(f"{uid}: kit_tests needs kit_version on {cid}")
                if tests and mode != "automated":
                    err(f"{uid}: kit_tests is not allowed because the mode is {mode}")
                for t in tests:
                    if not re.match(KIT_TEST_ID, t):
                        err(f"{uid}: kit test ID {t} does not match {KIT_TEST_ID}")
                if kv is not None and mode == "automated" and not tests:
                    err(f"{uid}: automated {'sub-item' if subs else 'criterion'} needs kit_tests because {cid} pins kit_version {kv}")
            for t in sorted({t for t in names if names.count(t) > 1}):
                err(f"{cid}: kit test ID {t} is used more than once")


def testdata_context(ref_type: str = "", ref: str = "") -> dict:
    """What check_testdata needs besides the test-data files: the TR- entries, the IG index, the IND- IDs and the git ref."""
    index_path = ROOT / "ig" / "index.json"
    return {"tr": {e["id"]: e for e in load_yaml(ROOT / "registers" / "traceability.yaml").get("entries", [])},
            "index": json.loads(index_path.read_text(encoding="utf-8"))["igs"] if index_path.exists() else {},
            "indicators": register_ids("indicators.yaml", "id"), "ref_type": ref_type, "ref": ref}


def td_units(doc: dict) -> list[tuple[str, dict]]:
    """[(ID, {field key: field})] of a section file. A row of B or C is the template with its own fields on top."""
    if doc["section"] in ("A", "D"):
        return [(s["id"], s.get("fields") or {}) for s in doc["scenarios"] if s.get("status") == "active"]
    return [("template", doc["template"])] + [(r["id"], {**doc["template"], **(r.get("fields") or {})}) for r in doc["rows"]]


def td_own(doc: dict) -> list[tuple[str, dict]]:
    """[(ID, {field key: field})] with only the fields that each scenario, the template or a row writes itself."""
    if doc["section"] in ("A", "D"):
        return td_units(doc)
    return [("template", doc["template"])] + [(r["id"], r.get("fields") or {}) for r in doc["rows"]]


def td_gens(doc: dict):
    """(unit, name, generator) of every generator in a section file: fields, slots and the `gen` of a D change."""
    for uid, fields in td_units(doc):
        for key, f in fields.items():
            yield uid, key, f["gen"]
    for name, slot in (doc.get("slots") or {}).items():
        yield "slots", name, slot["gen"]
    for s in doc.get("scenarios") or []:
        if s.get("status") == "active" and "gen" in (s.get("change") or {}):
            yield s["id"], s["change"]["field"], s["change"]["gen"]


def check_testdata_references(td: dict, criteria: dict, ctx: dict, err) -> None:
    """R-exercises, R-trace, R-element, R-valueset and R-same."""
    active_ids = {c["id"] for items in criteria.values() for c in active(items)}
    active_ids |= {s["id"] for items in criteria.values() for c in active(items) for s in active_subs(c)}
    index = ctx["index"]
    elements = {e for ig in index.values() for p in ig["profiles"].values() for e in p["elements"]}
    valuesets = {u for ig in index.values() for u in ig.get("valuesets", [])}
    fields_of = {uid: fields for doc in td["sections"].values() for uid, fields in td_units(doc)}
    for doc in td["sections"].values():
        where = doc["_file"]
        cites = [(s["id"], s["exercises"]) for s in doc.get("scenarios") or [] if s.get("status") == "active"]
        cites += [(f"expected {e['key']}", e["exercises"]) for e in doc.get("expected") or []]
        for who, ids in cites:
            for i in ids:
                if i not in active_ids:
                    err(f"{where}: {who}: exercises {i}, which is not an active criterion or sub-item")
        for uid, fields in td_own(doc):
            for key, f in fields.items():
                tr = f.get("trace")
                if tr:
                    entry = ctx["tr"].get(tr)
                    allowed = [e for t in ((entry or {}).get("ig_trace") or {}).get("targets") or [] for e in t["elements"]]
                    if entry is None:
                        err(f"{where}: {uid}: {key}: trace {tr} is not in registers/traceability.yaml")
                    elif not any(f["element"] == a or f["element"].startswith(a + ".") for a in allowed):  # a child of a traced element is traced too: PHeReF 0.2.0 snapshots leave out unconstrained datatype children (Condition.code.text)
                        err(f"{where}: {uid}: {key}: element {f['element']} is not an element of {tr} ({', '.join(allowed)})")
                elif f["element"] not in elements:
                    err(f"{where}: {uid}: {key}: element {f['element']} is not in any profile of the pinned IGs")
        for uid, name, gen in td_gens(doc):
            url = (gen.get("valueset") or {}).get("url")
            if url and url not in valuesets and not url.startswith("http://hl7.org/fhir/ValueSet/"):
                err(f"{where}: {uid}: {name}: ValueSet {url} is not in the pinned IGs")
        # R-same: the target exists, and the references do not loop
        edges = {}
        for uid, fields in td_units(doc):
            for key, f in fields.items():
                ref = f["gen"].get("same")
                if ref is None:
                    continue
                tid, tkey = ref.split(":") if ":" in ref else (uid, ref)
                if tkey not in fields_of.get(tid, {}):
                    err(f"{where}: {uid}: {key}: same {ref} does not name a field")
                else:
                    edges[(uid, key)] = (tid, tkey)
        for start in edges:
            seen_nodes, node = [], start
            while node in edges and node not in seen_nodes:
                seen_nodes.append(node)
                node = edges[node]
            if node in seen_nodes and node == start:
                err(f"{where}: same references form a cycle: " + " -> ".join(f"{u}:{k}" for u, k in seen_nodes + [start]))


SLOT_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")


def plan_rows(section: dict, phase: str) -> list[dict]:
    """The plan of every counted row of a B or C file: plan columns, plus ownership and capability from the facility slot.
    A row with duplicate_of is a second copy and is left out (IND-02). Phase `after` applies the late `updates`."""
    slots, out = section.get("slots") or {}, []
    for r in section["rows"]:
        if r["plan"].get("duplicate_of"):
            continue
        plan = dict(r["plan"])
        where = ((slots.get(plan.get("facility")) or {}).get("gen") or {}).get("registry", {}).get("where") or {}
        plan.update({k: v for k, v in where.items() if k in ("ownership", "capability")})
        if phase == "after":
            for u in r.get("updates") or []:
                plan.update(u["set"])
        out.append(plan)
    return out


def plan_match(plan: dict, where: dict | None) -> bool:
    """`<col>: v` equals, `<col>_not: [..]` is none of, `<col>_in: [..]` is one of."""
    for key, want in (where or {}).items():
        if key.endswith("_not"):
            if plan.get(key[:-4]) in want:
                return False
        elif key.endswith("_in"):
            if plan.get(key[:-3]) not in want:
                return False
        elif plan.get(key) != want:
            return False
    return True


def plan_counts(section: dict, exp: dict) -> dict:
    """{value of the `by` column: number of matching rows}"""
    counts: dict = {}
    for p in plan_rows(section, exp["phase"]):
        if plan_match(p, exp.get("where")):
            counts[p.get(exp["by"])] = counts.get(p.get(exp["by"]), 0) + 1
    return counts


def plan_value(section: dict, exp: dict):
    """The value that the rows of a B or C file give for one expected entry: an int (count), a dict (count_by)
    or a list (rank, most first). avg_minutes depends on the run and has no value here."""
    if exp["measure"] == "count":
        return sum(1 for p in plan_rows(section, exp["phase"]) if plan_match(p, exp.get("where")))
    counts = plan_counts(section, exp)
    if exp["measure"] == "count_by":
        return counts
    if exp["measure"] == "rank":
        # shortcut: a tie would need the code displays, which the files do not hold; check_testdata rejects a tie
        return [k for k, _ in sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))]
    raise ValueError(f"{exp['measure']} has no value in the rows")


def check_testdata_sets(td: dict, ctx: dict, err) -> None:
    """R-plan, R-slot, R-avg, R-indicator and R-alias for Sections B and C."""
    for letter in "BC":
        doc = td["sections"].get(letter)
        if not doc:
            continue
        where, slots, rows = doc["_file"], doc.get("slots") or {}, doc["rows"]
        ids = [r["id"] for r in rows]
        for i in sorted({i for i in ids if ids.count(i) > 1}):
            err(f"{where}: row {i} is defined more than once")
        for r in rows:
            if not r["id"].startswith(f"TD-{letter}"):
                err(f"{where}: {r['id']}: the ID of a row in this file MUST start with TD-{letter}")
        for name, slot in slots.items():
            for d in slot.get("distinct_from") or []:
                if d not in slots:
                    err(f"{where}: slot {name}: distinct_from {d} is not a slot")
        columns = {c for r in rows for c in r["plan"]} | {"ownership", "capability"}
        reads = set()
        for f in doc["template"].values():
            g = f["gen"]
            if "from_plan" in g:
                reads.add(g["from_plan"])
            elif "from_plan" in g.get("age", {}):
                reads.add(g["age"]["from_plan"])
        for r in rows:
            for col in sorted(reads):
                if col not in r["plan"]:
                    err(f"{where}: {r['id']}: no plan column {col}, which the template reads (from_plan)")
            for col, cell in r["plan"].items():
                if isinstance(cell, str) and SLOT_NAME.match(cell) and cell not in slots:
                    err(f"{where}: {r['id']}: plan {col} {cell} is not a slot")
            period, month = r["plan"].get("period"), None
            for f in (r.get("fields") or {}).values():
                if f["element"] == "ServiceRequest.authoredOn":
                    month = (f["gen"].get("datetime") or {}).get("month")
            if period and month is not None and (period, month) not in (("reporting", -1), ("following", 0)):
                err(f"{where}: {r['id']}: plan period {period} does not agree with the month {month} of referral.authored")
        keys = [e["key"] for e in doc["expected"]]
        for k in sorted({k for k in keys if keys.count(k) > 1}):
            err(f"{where}: expected key {k} is used more than once")
        for e in doc["expected"]:
            who = f"{where}: expected {e['key']}"
            if ctx["indicators"] and e["indicator"] not in ctx["indicators"]:
                err(f"{who}: indicator {e['indicator']} is not in registers/indicators.yaml")
            used = [e.get("by")] + [k.removesuffix("_not").removesuffix("_in") if k.endswith(("_not", "_in")) else k for k in e.get("where") or {}]
            for col in used:
                if col and col not in columns:
                    err(f"{who}: {col} is not a plan column")
            if e["measure"] == "avg_minutes":
                if "value" in e:
                    err(f"{who}: avg_minutes depends on the run, so it MUST NOT have a value")
                continue
            got = plan_value(doc, e)
            if e["measure"] == "rank" and len(set(plan_counts(doc, e).values())) != len(got):
                err(f"{who}: two values tie, and the files do not hold the code displays that break a tie")
            if e.get("value") != got:
                err(f"{who}: value {e.get('value')}, rows give {got}")
        if letter == "C":
            aliases = {}
            for r in rows:
                aliases.setdefault(r.get("alias"), []).append(r["id"])
            for a, owners in sorted((a, w) for a, w in aliases.items() if a and len(w) > 1):
                err(f"{where}: alias {a} is used by {' and '.join(owners)}")
            for n in range(1, 7):
                if f"C{n}" not in aliases:
                    err(f"{where}: alias C{n} has no row")
        elif any(r.get("alias") for r in rows):
            err(f"{where}: only the rows of Section C have an alias")


KIND_KEYS = {"missing_element": ("base", "change"), "malformed_value": ("base", "change"),
             "nonexistent_reference": ("base", "change"), "double_submission": ("base", "repeat_send"),
             "fault": ("fault",), "credential": ("token_lifespan_s",), "manual": ()}


def check_testdata_scenarios(td: dict, criteria: dict, ctx: dict, err, warn) -> None:
    """IDs that are never reused, the keys that each kind of Section D scenario needs, and the citations in the criteria and in registers/traceability.yaml (R-cite, R-base)."""
    used: dict[str, str] = {}
    for letter, doc in td["sections"].items():
        where = doc["_file"]
        for item in doc.get("scenarios") or doc["rows"]:
            i = item["id"]
            if i in used:
                err(f"{where}: {i} is already used in {used[i]} (IDs are never reused)")
            used[i] = where
            if not i.startswith(f"TD-{letter}"):
                err(f"{where}: {i}: the ID of an item in this file MUST start with TD-{letter}")
    a_fields = {s["id"]: s.get("fields") or {} for s in (td["sections"].get("A") or {}).get("scenarios", []) if s["status"] == "active"}
    for s in (td["sections"].get("A") or {}).get("scenarios", []):
        if "kind" in s:
            err(f"testdata/A.yaml: {s['id']}: kind belongs to Section D")
    d = td["sections"].get("D") or {}
    for s in d.get("scenarios", []):
        if s["status"] != "active":
            continue
        who = f"{d['_file']}: {s['id']}"
        if "kind" not in s:
            err(f"{who}: a scenario of Section D needs kind")
            continue
        for k in KIND_KEYS[s["kind"]]:
            if k not in s:
                err(f"{who}: kind {s['kind']} needs {k}")
        if s["kind"] == "manual" and not s["expected"].get("note"):
            err(f"{who}: kind manual needs expected.note")
        if "base" in s and s["base"] not in a_fields:
            err(f"{who}: base {s['base']} is not a scenario of Section A")
        elif "change" in s and s["change"]["field"] not in a_fields.get(s.get("base"), {}):
            err(f"{who}: change field {s['change']['field']} is not a field of {s['base']}")
    # R-cite: the guides cite TD-D and C1 to C6, and each citation needs a definition
    defined = {"TD-D": {s["id"] for s in d.get("scenarios", []) if s["status"] == "active"},
               "C": {r.get("alias") for r in (td["sections"].get("C") or {}).get("rows", [])}}
    cited = set()
    for items in criteria.values():
        for c in active(items):
            text = " ".join([c.get("title") or "", c.get("developer_guide") or "", c.get("validator_guide") or ""]
                            + [s["text"] for s in active_subs(c)])
            path = c["_file"].replace("\\", "/")
            for x in sorted(set(re.findall(r"\bTD-D[0-9]{2}\b", text))):
                cited.add(x)
                if x not in defined["TD-D"]:
                    err(f"{path} cites {x}, which testdata/D.yaml does not define")
            for x in sorted(set(re.findall(r"\bC[1-6]\b", text))):
                if x not in defined["C"]:
                    err(f"{path} cites {x}, which testdata/C.yaml does not define")
    # the register of FHIR traceability cites test data too (every text value of an entry)
    def strings(v):
        return [v] if isinstance(v, str) else [x for i in (v.values() if isinstance(v, dict) else v if isinstance(v, list) else []) for x in strings(i)]
    for tid, entry in sorted(ctx["tr"].items()):
        text = " ".join(strings(entry))
        for x in sorted(set(re.findall(r"\bTD-D[0-9]{2}\b", text))):
            cited.add(x)
            if x not in defined["TD-D"]:
                err(f"registers/traceability.yaml: {tid} cites {x}, which testdata/D.yaml does not define")
        for x in sorted(set(re.findall(r"\bC[1-6]\b", text))):
            if x not in defined["C"]:
                err(f"registers/traceability.yaml: {tid} cites {x}, which testdata/C.yaml does not define")
    for i in sorted(defined["TD-D"] - cited):
        warn(f"testdata/D.yaml: {i} is not cited by any criterion (name it in the guide that exercises it)")


DURATION = re.compile(r"(-?)P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
ITEM_GROUPS = ("referral", "task", "complaint")     # the fields of an item. A patient, a practitioner or the vital signs are not items.


def duration_seconds(text: str) -> int:
    """Seconds of an ISO 8601 duration (a year is 365 days and a month is 30 days)."""
    sign, y, mo, d, h, mi, s = DURATION.match(text).groups()
    total = ((int(y or 0) * 365 + int(mo or 0) * 30 + int(d or 0)) * 24 + int(h or 0)) * 3600 + int(mi or 0) * 60 + int(s or 0)
    return -total if sign else total


def td_times(fields: dict) -> dict:
    """{field key: (anchor, low, high)} in seconds, for the datetime generators with the anchor reveal or action."""
    out = {}
    for key, f in fields.items():
        g = f["gen"].get("datetime")
        if g and g["anchor"] in ("reveal", "action"):
            off = g.get("offset", "PT0S")
            lo, hi = (duration_seconds(off[0]), duration_seconds(off[1])) if isinstance(off, list) else (duration_seconds(off),) * 2
            out[key] = (g["anchor"], lo, hi)
    return out


def check_testdata_chronology(td: dict, err) -> None:
    """The `after` key, the action anchor and the chronology of Section A.

    `after` names an earlier scenario. The scenario is due only when the step of that scenario is done: a matched registrant
    transaction (send, update), or a successful write of ACHIEVE to the SHR (none, receive). A scenario that links to a scenario with
    `after`, to a scenario that the registrant sends, or to one that the registrant updates, has `after` too: the order runs through
    the whole arc.

    An action time is the time at which a step runs. It is later than the reveal time and later than every time of an earlier
    step of the same arc. A registrant never gets an identifier for an item that it sends: the registrant's EMR assigns it."""
    doc = td["sections"].get("A")
    if not doc:
        return
    where = doc["_file"]
    scen = {s["id"]: s for s in doc["scenarios"] if s["status"] == "active"}
    times = {sid: td_times(s.get("fields") or {}) for sid, s in scen.items()}
    preds: dict[str, set] = {}
    for sid, s in scen.items():
        fields = s.get("fields") or {}
        before = set()
        after = s.get("after")
        if after is not None:
            if after not in scen:
                err(f"{where}: {sid}: after {after} is not a scenario of Section A")
            elif list(scen).index(after) >= list(scen).index(sid):
                err(f"{where}: {sid}: after {after} is not an earlier scenario of Section A")
            else:
                before.add(after)
        pointed = set()      # the scenarios whose items this scenario links to
        for key, f in fields.items():
            ref = f["gen"].get("same")
            if ref and ":" in ref:
                target, tkey = ref.split(":")
                if target in scen and target != sid and tkey.split(".")[0] in ITEM_GROUPS:
                    before.add(target)
                    pointed.add(target)
        for target in sorted(pointed):
            if scen[target]["awaits"] == "send":
                if after != target:
                    err(f"{where}: {sid}: a same value points to {target}, which the registrant sends, so the scenario MUST have after: {target}")
            elif after is None and "after" in scen[target]:
                err(f"{where}: {sid}: a same value points to {target}, which has an after key, so the scenario MUST have after")
            elif after is None and scen[target]["awaits"] == "update":
                err(f"{where}: {sid}: a same value points to {target}, which the registrant updates, so the scenario MUST have after")
        preds[sid] = before
        if s["awaits"] == "send":
            for key in ("referral.identifier", "task.identifier"):
                if key in fields:
                    err(f"{where}: {sid}: {key}: the registrant's EMR assigns this identifier, so it MUST NOT have a generator")
        for key, (anchor, lo, hi) in times[sid].items():
            if anchor == "action" and min(lo, hi) < 0:
                err(f"{where}: {sid}: {key}: an action offset MUST NOT be negative")
        order = list(fields)
        for inv in s.get("invariants") or []:
            if "before" not in inv:
                continue
            a, b = inv["before"]
            if a not in times[sid] or b not in times[sid]:
                continue
            (ka, la, ha), (kb, lb, hb) = times[sid][a], times[sid][b]
            if ka == "action" and kb == "reveal":
                err(f"{where}: {sid}: before [{a}, {b}]: an action time is later than a reveal time")
            elif ka == kb and la >= hb and not (ka == "action" and order.index(a) < order.index(b)):
                err(f"{where}: {sid}: before [{a}, {b}]: {a} can never be before {b}")
    def ancestors(sid, seen=()):
        out = set()
        for p in preds.get(sid, ()):
            if p not in seen:
                out |= {p} | ancestors(p, seen + (sid,))
        return out
    for sid in scen:
        for anc in sorted(ancestors(sid)):
            if any(v[0] == "action" for v in times[anc].values()):
                for key, (anchor, lo, hi) in times[sid].items():
                    if anchor == "reveal":
                        err(f"{where}: {sid}: {key}: this scenario comes after {anc}, so every time MUST use the action anchor")
                break
        for p in sorted(preds[sid]):    # history that comes before a step is in order with it
            mine = [v for v in times[sid].values() if v[0] == "reveal"]
            theirs = [v for v in times[p].values() if v[0] == "reveal"]
            if mine and theirs and min(v[1] for v in mine) < max(v[2] for v in theirs):
                err(f"{where}: {sid}: this scenario has a time that is earlier than a time of {p}, which it follows")


def check_testdata(td: dict, criteria: dict, ctx: dict, err, warn) -> None:
    """Rules of testdata/*.yaml that the JSON Schema cannot express."""
    check_testdata_references(td, criteria, ctx, err)
    check_testdata_sets(td, ctx, err)
    check_testdata_scenarios(td, criteria, ctx, err, warn)
    check_testdata_chronology(td, err)
    where = "testdata/identifiers.yaml"
    release = ctx.get("ref_type") == "tag" and "-rc" not in ctx.get("ref", "")
    for kind, k in td["identifiers"].items():
        example, layout = str(k.get("example", "")), k.get("layout")
        if not re.fullmatch(k["pattern"], example):
            err(f"{where}: {kind}: example {example} does not match its pattern {k['pattern']}")
        if layout:
            sep, groups = layout.get("separator"), layout.get("groups")
            plain = example.replace(sep, "") if sep else example      # the characters without the separator
            if not plain.startswith(layout["prefix"]):
                err(f"{where}: {kind}: example {example} does not start with the test prefix {layout['prefix']}")
            size = len(layout["prefix"]) + layout.get("org_digits", 0) + layout.get("serial_digits", 0) + (layout.get("check") == "luhn")
            if len(plain) != size:
                err(f"{where}: {kind}: example {example} has {len(plain)} characters, the layout gives {size}")
            if sep and not groups:
                err(f"{where}: {kind}: separator needs groups")
            if groups and sum(groups) != size:
                err(f"{where}: {kind}: groups add up to {sum(groups)} digits, the layout gives {size}")
            elif groups and sep and len(plain) == size and example != sep.join(
                    plain[sum(groups[:i]):sum(groups[:i + 1])] for i in range(len(groups))):
                err(f"{where}: {kind}: example {example} does not follow the groups {groups}")
        systems = {s for ig in ctx["index"].values() for s in ig.get("identifier_systems", {})}
        if k.get("slice") and ctx["index"] and k["slice"] not in systems:
            err(f"{where}: {kind}: slice {k['slice']} has no fixed system in ig/index.json (run python scripts/ig_index.py)")
        if k.get("placeholder"):
            (err if release else warn)(f"{where}: {kind}: placeholder range, the DOH has not issued the test range yet"
                                       + ("; a release tag MUST NOT carry a placeholder (an -rc tag MAY)" if release else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--counts", action="store_true", help="print the Count Register")
    args = ap.parse_args()

    # ---- schema
    sheets_doc = load_yaml(ROOT / "criteria" / "sheets.yaml")
    validate(validator("sheets.schema.json"), sheets_doc, "criteria/sheets.yaml")
    scoring = load_scoring()
    validate(validator("scoring.schema.json"), scoring, "scoring.yaml")
    legacy_doc = load_yaml(ROOT / "criteria" / "retired-legacy.yaml") or {"retired": []}
    validate(validator("retired-legacy.schema.json"), legacy_doc, "criteria/retired-legacy.yaml")
    profile_doc = load_yaml(ROOT / "criteria" / "profile.yaml")
    validate(validator("profile.schema.json"), profile_doc, "criteria/profile.yaml")
    profile_keys = []
    for s in profile_doc.get("sections") or []:
        profile_keys += [f.get("key") for f in s.get("fields") or []]
        team = s.get("team") or {}
        roles = [r.get("key") for r in team.get("roles") or []]
        profile_keys += [k + x for k in roles for x in ("", "_agency", "_designation")]
        for k in team.get("sign_off") or []:
            if k not in roles:
                err(f"criteria/profile.yaml: sign_off '{k}' is not a role of the team")
        for k in roles:
            if k not in (team.get("sign_off") or []):
                err(f"criteria/profile.yaml: role '{k}' is missing from sign_off, so it would have no row to sign")
    for k in sorted({k for k in profile_keys if profile_keys.count(k) > 1}):
        err(f"criteria/profile.yaml: key '{k}' is used more than once (a role key also uses <key>_agency and <key>_designation)")
    for k in PROFILE_KEYS_USED:
        if k not in profile_keys:
            err(f"criteria/profile.yaml: field key '{k}' is missing; the Summary, Printed Report, Certificate or team check reads it")
    # the System Profile of the public self-assessment site (a copy of ACHIEVE's; build_web.py --public)
    public_doc = load_yaml(ROOT / "criteria" / "profile-public.yaml")
    validate(validator("profile.schema.json"), public_doc, "criteria/profile-public.yaml")
    public_keys = [f.get("key") for s in public_doc.get("sections") or [] for f in s.get("fields") or []]
    if any(s.get("team") for s in public_doc.get("sections") or []):
        err("criteria/profile-public.yaml: the public form has no evaluation team")
    for k in sorted({k for k in public_keys if public_keys.count(k) > 1}):
        err(f"criteria/profile-public.yaml: key '{k}' is used more than once")
    for k in ("vendor", "system_name", "version", "build", "eval_type"):
        if k not in public_keys:
            err(f"criteria/profile-public.yaml: field key '{k}' is missing; the Summary or the self-assessment report reads it")
    reg_v = validator("register.schema.json")
    for p in sorted((ROOT / "registers").glob("*.yaml")):
        validate(reg_v, load_yaml(p), str(p.relative_to(ROOT)))

    sheets = load_sheets()
    sheet_keys = [s["key"] for s in sheets]
    crit_v = validator("criterion.schema.json")

    # files in unknown folders
    for p in (ROOT / "criteria").glob("*/*.yaml"):
        if p.parent.name not in sheet_keys:
            err(f"{p.relative_to(ROOT)}: folder '{p.parent.name}' is not a sheet in criteria/sheets.yaml")

    criteria = load_criteria()
    seen: dict[str, str] = {}

    def claim(i, where):
        if i in seen:
            err(f"{where}: ID {i} is already used in {seen[i]} (IDs are never reused)")
        else:
            seen[i] = where

    for legacy in load_legacy_retired():
        claim(legacy["id"], "criteria/retired-legacy.yaml")

    tb, src, tr = register_ids("technical-baseline.yaml", "ref"), register_ids("sources.yaml", "ref"), register_ids("traceability.yaml", "id")

    for sheet in sheets:
        key = sheet["key"]
        files = {c["id"] for c in criteria[key]}
        for i in sheet["order"]:
            if i not in files:
                err(f"criteria/sheets.yaml: sheet {key} lists {i} in 'order' but criteria/{key}/{i}.yaml does not exist")
        for i in sorted(files - set(sheet["order"])):
            warn(f"criteria/{key}/{i}.yaml is not in the 'order' list of sheet {key} in criteria/sheets.yaml; it is placed at the end")
        if key not in scoring["thresholds"]:
            err(f"scoring.yaml: no threshold for sheet {key}")
        for c in criteria[key]:
            where = c.pop("_file")
            c["_file"] = where
            data = {k: v for k, v in c.items() if not k.startswith("_")}
            validate(crit_v, data, where)
            if Path(where).stem != c.get("id"):
                err(f"{where}: file name must match id '{c.get('id')}'")
            claim(c["id"], where)
            subs = c.get("sub_items") or []
            for n, s in enumerate(subs, 1):
                claim(s["id"], where)
                if not s["id"].startswith(c["id"] + "."):
                    err(f"{where}: sub-item {s['id']} must start with {c['id']}.")
            if c.get("status", "active") != "active":
                if c.get("replaced_by") and c["replaced_by"] not in seen and not any(
                        c["replaced_by"] == x["id"] or c["replaced_by"] in [s["id"] for s in x.get("sub_items") or []]
                        for items in criteria.values() for x in items):
                    err(f"{where}: replaced_by {c['replaced_by']} does not exist")
                if not c.get("retired_in") or not c.get("reason"):
                    err(f"{where}: a {c['status']} criterion needs retired_in and reason")
                continue
            act_subs = active_subs(c)
            if c["scoring"] in ("count", "all-or-nothing") and not act_subs:
                err(f"{where}: scoring '{c['scoring']}' needs at least one active sub-item")
            if c["scoring"] in ("binary", "tier") and act_subs:
                err(f"{where}: scoring '{c['scoring']}' cannot have sub-items (use count or all-or-nothing)")
            if c["critical"] == "subs" and not any(s["critical"] for s in act_subs):
                err(f"{where}: critical is 'subs' but no sub-item is critical")
            t = c.get("traces", {})
            for x in t.get("technical_baseline", []):
                if tb and x not in tb:
                    err(f"{where}: trace {x} not found in registers/technical-baseline.yaml")
            for x in t.get("sources", []):
                if src and x not in src:
                    err(f"{where}: trace {x} not found in registers/sources.yaml")
            for x in t.get("fhir_traceability", []):
                if tr and x not in tr:
                    err(f"{where}: trace {x} not found in registers/traceability.yaml")

    check_automation(criteria, err)

    for legacy in load_legacy_retired():
        r = legacy.get("replaced_by")
        if r and r not in seen:
            err(f"criteria/retired-legacy.yaml: {legacy['id']} replaced_by {r} does not exist")

    pol = scoring["policy"]
    if pol["status"] == "Approved" and not all(pol[k] for k in ("approved_by", "date_approved", "reference")):
        err("scoring.yaml: policy status is Approved but approved_by, date_approved or reference is empty")

    tabs = [s["tab"] for s in sheets]
    for t in {t for t in tabs if tabs.count(t) > 1}:
        err(f"criteria/sheets.yaml: tab '{t}' is used by more than one sheet")

    level_parts = [p for lvl in scoring["levels"] for p in lvl["parts"]]
    if sorted(level_parts) != sorted(sheet_keys):
        err("scoring.yaml: levels.parts must list every sheet exactly once")

    # ---- FHIR traceability against the pinned IG versions (dependencies.yaml)
    check_trace(criteria, err)

    # ---- reference layer: form help and criterion `terms` must resolve to something the web tool can link
    check_reference(err, warn)

    # ---- test-data rules (testdata/)
    td = load_testdata()
    td_v = validator("testdata.schema.json")
    validate(td_v, {"kinds": td["identifiers"]}, "testdata/identifiers.yaml")
    for letter, doc in td["sections"].items():
        validate(td_v, {k: v for k, v in doc.items() if k != "_file"}, doc["_file"])
    check_testdata(td, criteria, testdata_context(os.environ.get("GITHUB_REF_TYPE", ""), os.environ.get("GITHUB_REF_NAME", "")), err, warn)

    # ---- report
    for w in warnings:
        print(f"WARNING  {w}")
    for e in errors:
        print(f"ERROR    {e}")
    rows = counts(criteria)
    total = {k: sum(r[k] for r in rows.values()) for k in next(iter(rows.values()))}
    if args.counts or not errors:
        print("\nCount Register")
        print(f"{'Sheet':6} {'Criteria':>8} {'Critical':>8} {'★ subs':>7} {'Subs':>5} {'Info':>5} {'Scored':>6}")
        for k, r in list(rows.items()) + [("TOTAL", total)]:
            print(f"{k:6} {r['criteria']:>8} {r['critical_criteria']:>8} {r['critical_sub_items']:>7} {r['sub_items']:>5} {r['info_only']:>5} {r['scored_criteria']:>6}")
    print(f"\n{len(errors)} error(s), {len(warnings)} warning(s).")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
