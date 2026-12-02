# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""The test-data rules (testdata/*.yaml): schema, identifier ranges and the checks of scripts/check.py.

    python tests/test_testdata.py
"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from common import ROOT, load_testdata  # noqa: E402
import check  # noqa: E402

EXAMPLE_A = {
    "section": "A", "title": "Test referral", "used_in": ["TS0", "TS1", "TS2"],
    "scenarios": [{
        "id": "TD-A01", "status": "active", "purpose": "One complete referral.", "exercises": ["TS1-04.1"],
        "repeat": 1, "awaits": "send",
        "fields": {
            "patient.birth_date": {"element": "Patient.birthDate", "trace": "TR-016", "gen": {"age": {"years": [1, 80]}}},
            "referral.authored": {"element": "ServiceRequest.authoredOn", "trace": "TR-023",
                                  "gen": {"datetime": {"anchor": "reveal", "offset": ["-PT2H", "-PT10M"]}}},
            "complaint.text": {"element": "Condition.code.text", "trace": "TR-030", "gen": {"text": {"words": [3, 8], "with_tag": True}}},
            "vitals.heart_rate": {"element": "Observation.value[x]", "trace": "TR-033",
                                  "gen": {"int": {"min": 55, "max": 120, "unit": {"ucum": "/min", "display": "beats/minute"}}}},
        },
        "invariants": [{"before": ["patient.birth_date", "referral.authored"]}],
    }],
}
EXAMPLE_B = {
    "section": "B", "title": "Reconciliation set", "used_in": ["L3"],
    "slots": {"F1": {"gen": {"registry": {"name": "nhfr", "where": {"ownership": "private", "sandbox": True}}}},
              "F2": {"gen": {"registry": {"name": "nhfr", "where": {"ownership": "government", "sandbox": True}}}, "distinct_from": ["F1"]}},
    "template": {"patient.gender": {"element": "Patient.gender", "trace": "TR-017", "gen": {"from_plan": "sex"}}},
    "rows": [{"id": "TD-B01", "plan": {"direction": "outgoing", "status": "completed", "facility": "F1", "sex": "female"}}],
    "expected": [{"key": "total_linelist", "label": "Total referrals in linelist", "indicator": "IND-01", "exercises": ["L3-03"],
                  "measure": "count", "where": {"status_not": ["cancelled"]}, "phase": "before", "value": 1},
                 {"key": "tat_minutes", "label": "Average turnaround time", "indicator": "IND-08", "exercises": ["L3-09"],
                  "measure": "avg_minutes", "phase": "before"}],
}
EXAMPLE_C = {
    "section": "C", "title": "Month boundary set", "used_in": ["L3"],
    "slots": {"F1": {"gen": {"registry": {"name": "nhfr"}}}},
    "template": {"patient.gender": {"element": "Patient.gender", "trace": "TR-017", "gen": {"from_plan": "sex"}}},
    "rows": [{"id": "TD-C01", "alias": "C1", "plan": {"direction": "incoming", "status": "received", "facility": "F1"},
              "fields": {"referral.authored": {"element": "ServiceRequest.authoredOn", "trace": "TR-023",
                                               "gen": {"datetime": {"anchor": "month_end", "month": -1, "time": "23:50:00"}}}},
              "updates": [{"after": "first_report", "set": {"status": "completed"}}]}],
    "expected": [],
}
EXAMPLE_D = {
    "section": "D", "title": "Exception set", "used_in": ["TS3"],
    "scenarios": [
        {"id": "TD-D01", "status": "active", "purpose": "Patient birth date left blank.", "exercises": ["TS3-01.1"],
         "kind": "missing_element", "base": "TD-A01", "change": {"field": "patient.birth_date", "op": "remove"},
         "mode": "automated", "awaits": "send",
         "expected": {"first_attempt": "blocked_or_rejected", "http": ["none", "4xx"], "after_correction": "one_accepted", "shr_count": 1}},
        {"id": "TD-D16", "status": "active", "purpose": "SHR unreachable from the receiving EMR.", "exercises": ["TS3-09.1"],
         "kind": "fault", "fault": {"abort": {"http_status": 503}}, "mode": "observed", "awaits": "receive",
         "expected": {"first_attempt": "n/a", "http": ["5xx"], "after_correction": "n/a", "shr_count": 2}},
        {"id": "TD-D19", "status": "active", "purpose": "Cross-facility access is blocked.", "exercises": ["TEC-09.2"],
         "kind": "manual", "mode": "manual", "awaits": "none",
         "expected": {"first_attempt": "n/a", "http": [], "after_correction": "n/a", "shr_count": 0,
                      "note": "User B cannot list, search or open the referrals of Facility A."}},
    ],
}


def schema_errors(doc):
    return list(check.validator("testdata.schema.json").iter_errors(doc))


def field(**kw):
    """Section A file with one field that has the given keys."""
    doc = copy.deepcopy(EXAMPLE_A)
    doc["scenarios"][0]["fields"] = {"patient.x": {"element": "Patient.birthDate", **kw}}
    return doc


def td_with(**identifier_changes):
    td = load_testdata()
    for kind, change in identifier_changes.items():
        td["identifiers"][kind].update(change)
    return td


def run_check(td, ref_type="", ref=""):
    """(errors, warnings) of check_testdata for td, with the real criteria and registers."""
    errs, warns = [], []
    ctx = check.testdata_context(ref_type, ref)
    check.check_testdata(td, check.load_criteria(), ctx, errs.append, warns.append)
    return errs, warns


def test_schema_accepts_worked_examples():
    for doc in (EXAMPLE_A, EXAMPLE_B, EXAMPLE_C, EXAMPLE_D):
        assert not schema_errors(doc), [e.message for e in schema_errors(doc)]


def test_schema_rejects_two_generators():
    bad = field(gen={"const": 1, "int": {"min": 0, "max": 1}})
    assert schema_errors(bad)


def test_identifier_example_matches_pattern_and_prefix():
    msgs = run_check(td_with(philsys={"example": "123400420017"}))[0]
    assert any("philsys: example 123400420017 does not start with the test prefix 9990" in m for m in msgs), msgs


def test_placeholder_warns_on_branch_and_fails_on_release_tag():
    td = load_testdata()
    assert any("placeholder" in w for w in run_check(td, "branch", "main")[1])
    assert not run_check(td, "branch", "main")[0]
    assert any("placeholder" in e for e in run_check(td, "tag", "v1.1.0")[0])
    assert not run_check(td, "tag", "v1.1.0-rc1")[0]


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items()) if n.startswith("test_")]
    for t in tests:
        t()
    print(f"OK ({len(tests)} tests)")
