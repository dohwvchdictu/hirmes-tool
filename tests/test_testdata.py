# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""The test-data rules (testdata/*.yaml): schema, identifier ranges and the checks of scripts/check.py.

    python tests/test_testdata.py
"""
import copy
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from build_web import export  # noqa: E402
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


# ---- Task 2: Section A and the reference checks
def section_a():
    td = load_testdata()
    return td, td["sections"]["A"]["scenarios"][0]


def messages(td):
    errs, warns = run_check(td)
    return errs + warns


def test_exercises_must_be_active_ids():
    td, a01 = section_a()
    a01["exercises"].append("TS1-99.1")
    assert any("testdata/A.yaml: TD-A01: exercises TS1-99.1, which is not an active criterion or sub-item" in m for m in messages(td))


def test_element_must_be_in_trace_targets():
    td, a01 = section_a()
    a01["fields"]["patient.birth_date"] = {"element": "Patient.gender", "trace": "TR-016", "gen": {"age": {"years": [1, 80]}}}
    assert any("TD-A01: patient.birth_date: element Patient.gender is not an element of TR-016 (Patient.birthDate)" in m for m in messages(td))


def test_element_without_trace_must_be_indexed():
    td, a01 = section_a()
    a01["fields"]["patient.extra"] = {"element": "Patient.noSuchElement", "gen": {"const": 1}}
    assert any("TD-A01: patient.extra: element Patient.noSuchElement is not in any profile of the pinned IGs" in m for m in messages(td))


def test_valueset_must_be_in_pinned_igs_or_core():
    td, a01 = section_a()
    a01["fields"]["patient.core"] = {"element": "Patient.gender", "gen": {"valueset": {"url": "http://hl7.org/fhir/ValueSet/anything"}}}
    assert not any("patient.core" in m for m in messages(td))
    a01["fields"]["patient.gone"] = {"element": "Patient.gender", "gen": {"valueset": {"url": "https://fhir.doh.gov.ph/pheref/ValueSet/no-such-set"}}}
    assert any("TD-A01: patient.gone: ValueSet https://fhir.doh.gov.ph/pheref/ValueSet/no-such-set is not in the pinned IGs" in m for m in messages(td))


def test_same_reference_must_resolve_and_not_cycle():
    td, a01 = section_a()
    a01["fields"]["patient.one"] = {"element": "Patient.gender", "gen": {"same": "patient.no_such_field"}}
    assert any("TD-A01: patient.one: same patient.no_such_field does not name a field" in m for m in messages(td))
    td, a01 = section_a()
    a01["fields"]["patient.one"] = {"element": "Patient.gender", "gen": {"same": "patient.two"}}
    a01["fields"]["patient.two"] = {"element": "Patient.gender", "gen": {"same": "patient.one"}}
    assert any("same references form a cycle" in m for m in messages(td))


def test_ig_index_has_valuesets_and_identifier_systems():
    igs = json.loads((ROOT / "ig/index.json").read_text(encoding="utf-8"))["igs"]
    assert "Patient.identifier:PHCorePhilSysID" in igs["ph_core"]["identifier_systems"]
    assert igs["ph_core"]["valuesets"] and igs["pheref"]["valuesets"]


# ---- Task 3: Sections B and C with expected results
def section(letter):
    td = load_testdata()
    return td, td["sections"][letter]


def errors_of_check(td):
    return run_check(td)[0]


def test_literal_value_matches_rows():
    td, b = section("B")
    b["rows"][0]["plan"]["status"] = "cancelled"
    assert any("expected total_linelist: value 10, rows give 9" in m for m in errors_of_check(td))


def test_avg_minutes_has_no_literal():
    td, b = section("B")
    next(e for e in b["expected"] if e["measure"] == "avg_minutes")["value"] = 42
    assert any("expected tat_minutes: avg_minutes depends on the run, so it MUST NOT have a value" in m for m in errors_of_check(td))


def test_after_phase_applies_updates():
    c = load_testdata()["sections"]["C"]
    done = {"measure": "count", "where": {"status": "completed"}}
    assert check.plan_value(c, {**done, "phase": "before"}) == 0
    assert check.plan_value(c, {**done, "phase": "after"}) == 1       # C5 accepted -> completed


def test_slot_distinct_from_and_from_plan_columns_resolve():
    td, b = section("B")
    b["slots"]["F2"]["distinct_from"] = ["F9"]
    assert any("slot F2: distinct_from F9 is not a slot" in m for m in errors_of_check(td))
    td, b = section("B")
    b["rows"][2]["plan"]["facility"] = "F9"
    assert any("TD-B03: plan facility F9 is not a slot" in m for m in errors_of_check(td))
    td, b = section("B")
    del b["rows"][3]["plan"]["sex"]
    assert any("TD-B04: no plan column sex, which the template reads (from_plan)" in m for m in errors_of_check(td))


def test_indicator_ids_exist():
    td, b = section("B")
    b["expected"][0]["indicator"] = "IND-99"
    assert any("expected total_linelist: indicator IND-99 is not in registers/indicators.yaml" in m for m in errors_of_check(td))


def test_c_aliases_are_C1_to_C6_and_unique():
    td, c = section("C")
    assert [r["alias"] for r in c["rows"]] == ["C1", "C2", "C3", "C4", "C5", "C6"]
    c["rows"][5]["alias"] = "C5"
    msgs = errors_of_check(td)
    assert any("alias C5 is used by TD-C05 and TD-C06" in m for m in msgs)
    assert any("alias C6 has no row" in m for m in msgs)


# ---- Task 4: Section D and cross-references from criteria
def td_without(sid):
    td, d = section("D")
    d["scenarios"] = [x for x in d["scenarios"] if x["id"] != sid]
    return td


def scenario(td, sid):
    return next(x for x in td["sections"]["D"]["scenarios"] if x["id"] == sid)


def test_cited_td_d_without_scenario_is_error():
    msgs = errors_of_check(td_without("TD-D17"))
    assert any("criteria/L2D/TS3-09.yaml cites TD-D17, which testdata/D.yaml does not define" in m for m in msgs), msgs


def test_cited_c_alias_without_row_is_error():       # L3-17 cites C1
    td, c = section("C")
    c["rows"][0]["alias"] = None
    assert any("criteria/L3/L3-17.yaml cites C1, which testdata/C.yaml does not define" in m for m in errors_of_check(td))


def test_scenario_not_cited_anywhere_is_warning():   # exercised but never named in a guide
    td, d = section("D")
    d["scenarios"].append({**copy.deepcopy(d["scenarios"][0]), "id": "TD-D99"})
    errs, warns = run_check(td)
    assert any("testdata/D.yaml: TD-D99 is not cited by any criterion" in w for w in warns), warns
    assert not errs, errs


def test_base_must_be_section_a_and_change_field_must_exist():
    td, d = section("D")
    d["scenarios"][0]["base"] = "TD-A09"
    assert any("TD-D01: base TD-A09 is not a scenario of Section A" in m for m in errors_of_check(td))
    td, d = section("D")
    d["scenarios"][0]["change"]["field"] = "patient.no_such_field"
    assert any("TD-D01: change field patient.no_such_field is not a field of TD-A01" in m for m in errors_of_check(td))


def test_kind_specific_keys_required():
    td = load_testdata()
    del scenario(td, "TD-D16")["fault"]
    del scenario(td, "TD-D15")["token_lifespan_s"]
    del scenario(td, "TD-D08")["repeat_send"]
    del scenario(td, "TD-D19")["expected"]["note"]
    msgs = errors_of_check(td)
    for want in ("TD-D16: kind fault needs fault", "TD-D15: kind credential needs token_lifespan_s",
                 "TD-D08: kind double_submission needs repeat_send", "TD-D19: kind manual needs expected.note"):
        assert any(want in m for m in msgs), (want, msgs)


def test_td_ids_join_never_reused_set():
    td, d = section("D")
    old = copy.deepcopy(next(x for x in d["scenarios"] if x["id"] == "TD-D05"))
    next(x for x in d["scenarios"] if x["id"] == "TD-D05").update(status="retired", retired_in="1.2.0", reason="Replaced by TD-D03")
    d["scenarios"].append(old)                       # an active TD-D05 again
    assert any("TD-D05 is already used in testdata/D.yaml (IDs are never reused)" in m for m in errors_of_check(td))


# ---- Task 5: published in data.json
def test_export_has_testdata():
    with tempfile.TemporaryDirectory() as tmp:
        out = export(Path(tmp) / "site")
        data = json.loads((out / "data.json").read_text(encoding="utf-8"))
    assert data["testdata"]["schema"] == 1
    assert set(data["testdata"]["sections"]) == {"A", "B", "C", "D"}
    assert data["testdata"]["identifiers"]["philsys"]["system"].startswith("http")
    assert all(s["status"] == "active" for s in data["testdata"]["sections"]["D"]["scenarios"])
    assert "_file" not in json.dumps(data["testdata"])
    assert data["dependencies"]["igs"]["ph_core"]["package_sha256"]


def test_register_citing_missing_td_is_error():       # registers/traceability.yaml is read too
    td = load_testdata()
    errs, warns = [], []
    ctx = check.testdata_context()
    ctx["tr"]["TR-013"] = {**ctx["tr"]["TR-013"], "criteria": "TS1 TS1-04.1 · TS3-01, TD-D24"}
    check.check_testdata(td, check.load_criteria(), ctx, errs.append, warns.append)
    assert any("registers/traceability.yaml: TR-013 cites TD-D24, which testdata/D.yaml does not define" in m for m in errs), errs
    ctx["tr"]["TR-013"]["criteria"] = "TS1 TS1-04.1 · TS3-01"
    errs.clear()
    check.check_testdata(td, check.load_criteria(), ctx, errs.append, warns.append)
    assert not errs, errs


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items()) if n.startswith("test_")]
    for t in tests:
        t()
    print(f"OK ({len(tests)} tests)")
