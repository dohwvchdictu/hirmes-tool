# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""The automation block of a criterion (evidence-mode default and PH Test Kit mapping).

    python tests/test_automation.py
"""
import copy
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_web  # noqa: E402
import check  # noqa: E402


def sub(sid, mode=None, kit_tests=None):
    auto = {k: v for k, v in (("mode_default", mode), ("kit_tests", kit_tests)) if v is not None}
    return {"id": sid, "text": "x", "critical": False, **({"automation": auto} if auto else {})}


def crit(cid="TS1-01", mode="automated", kit_version=None, subs=None, kit_tests=None):
    auto = {k: v for k, v in (("mode_default", mode), ("kit_version", kit_version), ("kit_tests", kit_tests)) if v is not None}
    return {"id": cid, "status": "active", "scoring": "count" if subs else "binary", **({"automation": auto} if auto else {}),
            **({"sub_items": subs} if subs else {})}


def run_rules(c):
    errs = []
    check.check_automation({"X": [c]}, errs.append)
    return errs


def test_missing_mode_default_is_error():
    assert "TS1-01: automation.mode_default is missing" in run_rules(crit(mode=None))
    assert "TS1-01: automation.mode_default is missing" in run_rules({**crit(mode=None), "automation": {"kit_version": ">=0.3,<0.4"}})


def test_sub_item_inherits_mode():
    c = crit(mode="observed", subs=[sub("TS1-01.1"), sub("TS1-01.2", mode="manual")])
    assert [check.effective_mode(c, s) for s in c["sub_items"]] == ["observed", "manual"]
    pinned = crit(kit_version=">=0.3,<0.4", subs=[sub("TS1-01.1")])      # inherits automated, so it needs kit tests
    assert "TS1-01.1: automated sub-item needs kit_tests because TS1-01 pins kit_version >=0.3,<0.4" in run_rules(pinned)


def test_kit_version_pinned_requires_kit_tests_on_automated_subs():
    msgs = run_rules(crit(kit_version=">=0.3,<0.4", subs=[sub("TS1-01.3", mode="automated")]))
    assert "TS1-01.3: automated sub-item needs kit_tests because TS1-01 pins kit_version >=0.3,<0.4" in msgs
    assert not run_rules(crit(kit_version=">=0.3,<0.4", subs=[sub("TS1-01.3", mode="automated", kit_tests=["phcore-organization-nhfr-01"])]))
    assert "TS0-03: automated criterion needs kit_tests because TS0-03 pins kit_version >=0.3,<0.4" in run_rules(
        crit("TS0-03", kit_version=">=0.3,<0.4"))


def test_kit_tests_without_kit_version_is_error():
    msgs = run_rules(crit(subs=[sub("TS1-01.3", mode="automated", kit_tests=["phcore-organization-nhfr-01"])]))
    assert "TS1-01.3: kit_tests needs kit_version on TS1-01" in msgs


def test_kit_tests_on_observed_is_error():
    msgs = run_rules(crit(kit_version=">=0.3,<0.4", subs=[sub("TS1-01.3", mode="observed", kit_tests=["a-test"])]))
    assert "TS1-01.3: kit_tests is not allowed because the mode is observed" in msgs
    dup = run_rules(crit(kit_version=">=0.3,<0.4", subs=[sub("TS1-01.1", kit_tests=["a-test", "A Test"]), sub("TS1-01.2", kit_tests=["a-test"])]))
    assert "TS1-01.1: kit test ID A Test does not match ^[a-z0-9][a-z0-9_.-]*$" in dup
    assert "TS1-01: kit test ID a-test is used more than once" in dup


def test_kit_version_bad_range_is_error():
    assert "TS1-01: kit_version >=0.4,<0.3 has a lower bound that is not below the upper bound" in run_rules(
        crit(kit_version=">=0.4,<0.3", kit_tests=["a-test"]))
    assert "TS1-01: kit_version 0.3 is not a range like >=0.3,<0.4" in run_rules(crit(kit_version="0.3", kit_tests=["a-test"]))
    assert not run_rules(crit(kit_version=">=0.3,<0.4", kit_tests=["a-test"]))


def test_fhirpath_key_is_rejected_by_schema():
    doc = {"id": "TS1-01", "status": "active", "section": "s", "title": "t", "critical": "no", "weight": 1, "scoring": "binary",
           "validation_role": "v", "evidence": "e", "developer_guide": "d", "validator_guide": "v", "traces": {},
           "automation": {"mode_default": "automated", "fhirpath": "Patient.birthDate.exists()"}}
    v = check.validator("criterion.schema.json")
    assert any("fhirpath" in e.message for e in v.iter_errors(doc))
    doc["automation"] = {"mode_default": "automated", "kit_version": ">=0.3,<0.4", "kit_tests": ["a-test"]}
    assert not list(v.iter_errors(doc))
    doc["automation"]["mode_default"] = "magic"
    assert list(v.iter_errors(doc))


def test_automation_reaches_data_json():
    criteria = build_web.load_criteria()
    c = next(c for c in criteria["L2B"] if c.get("sub_items"))
    c = copy.deepcopy(c)
    c["automation"] = {"mode_default": "automated", "kit_version": ">=0.3,<0.4"}
    c["sub_items"][0]["automation"] = {"mode_default": "observed"}
    criteria["L2B"] = [c if x["id"] == c["id"] else x for x in criteria["L2B"]]
    real, build_web.load_criteria = build_web.load_criteria, lambda: criteria
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out = build_web.export(Path(tmp) / "site")
            data = json.loads((out / "data.json").read_text(encoding="utf-8"))
    finally:
        build_web.load_criteria = real
    got = next(x for s in data["sheets"] if s["key"] == "L2B" for x in s["criteria"] if x["id"] == c["id"])
    assert got["automation"] == {"mode_default": "automated", "kit_version": ">=0.3,<0.4"}
    assert got["sub_items"][0]["automation"] == {"mode_default": "observed"}


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items()) if n.startswith("test_")]
    for t in tests:
        t()
    print(f"OK ({len(tests)} tests)")
