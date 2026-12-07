# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""The test-data rules (testdata/*.yaml): schema, identifier ranges and the checks of scripts/check.py.

    python tests/test_testdata.py
"""
import copy
import json
import re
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
    msgs = run_check(td_with(philsys={"example": "1234-0042-0000-0017"}))[0]
    assert any("philsys: example 1234-0042-0000-0017 does not start with the test prefix 9990" in m for m in msgs), msgs


def test_identifier_formats_follow_ph_core():
    # PH Core 0.2.1 examples: PhilSys ID 1234-5678-9101-1213 (16 digits, 4-4-4-4), PhilHealth ID 63-584789845-5 (12 digits, 2-9-1)
    k = load_testdata()["identifiers"]
    assert re.fullmatch(k["philsys"]["pattern"], "1234-5678-9101-1213") and re.fullmatch(k["philhealth"]["pattern"], "63-584789845-5")
    assert not re.fullmatch(k["philsys"]["pattern"], "999000420017") and not re.fullmatch(k["philhealth"]["pattern"], "999100420017")
    for kind, groups in (("philsys", [4, 4, 4, 4]), ("philhealth", [2, 9, 1])):
        lay = k[kind]["layout"]
        assert lay["groups"] == groups and lay["separator"] == "-", kind
        digits = k[kind]["example"].replace("-", "")
        assert digits.startswith(lay["prefix"]) and len(digits) == sum(groups) == len(lay["prefix"]) + lay["org_digits"] + lay["serial_digits"]
        assert "-".join(digits[sum(groups[:i]):sum(groups[:i + 1])] for i in range(len(groups))) == k[kind]["example"], kind


def test_identifier_groups_must_add_up_to_the_layout():
    msgs = run_check(td_with(philsys={"layout": {"prefix": "9990", "org_digits": 4, "serial_digits": 8, "check": "none",
                                                 "groups": [4, 4, 4, 3], "separator": "-"}}))[0]
    assert any("philsys: groups add up to 15 digits, the layout gives 16" in m for m in msgs), msgs
    msgs = run_check(td_with(philsys={"layout": {"prefix": "9990", "org_digits": 4, "serial_digits": 8, "check": "none", "separator": "-"}}))[0]
    assert any("philsys: separator needs groups" in m for m in msgs), msgs


def test_shipped_ranges_are_adopted():
    # v1.0.0 adopts 9990 (PhilSys) and 9991 (PhilHealth) as the test ranges, so a release tag passes
    td = load_testdata()
    assert not any(k.get("placeholder") for k in td["identifiers"].values())
    assert not run_check(td, "tag", "v1.0.0")[0]

def test_placeholder_warns_on_branch_and_fails_on_release_tag():
    td = td_with(philsys={"placeholder": True})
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


def test_ig_index_has_the_back_referral_of_pheref_0_2_0():
    pheref = json.loads((ROOT / "ig/index.json").read_text(encoding="utf-8"))["igs"]["pheref"]
    assert pheref["version"] == "0.2.0" and pheref["git_commit"].startswith("430b03e")    # the commit of tag 0.2.0
    base = "https://fhir.doh.gov.ph/pheref/StructureDefinition/"
    for p in ("ereferral-back-referral-service-request", "ereferral-back-referral-encounter",
              "ereferral-medication-request", "ereferral-medication-statement"):
        assert base + p in pheref["profiles"], p
    reqs = pheref["requirements"]
    assert "REF-18" in reqs and "BREF-18" in reqs and "BREF-34" in reqs    # the data dictionary has forward and back-referral rows
    assert reqs["BREF-22"]["fhir_element"] == "ServiceRequest.patientInstruction"
    assert all(re.fullmatch(r"B?REF-[0-9]+", k) for k in reqs)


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
    assert any("criteria/L4/TS3-09.yaml cites TD-D17, which testdata/D.yaml does not define" in m for m in msgs), msgs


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
    d["scenarios"][0]["base"] = "TD-A99"
    assert any("TD-D01: base TD-A99 is not a scenario of Section A" in m for m in errors_of_check(td))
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


# ---- Clinical scenarios: three arcs of one story, and the variants
# The registrant acts only as its own facility. Its facility data come from its own system (the header of testdata/A.yaml).
ARCS = {                               # the referrals of each arc, in order. The registrant is the first facility in arc 1.
    1: ["TD-A03", "TD-A04", "TD-A05", "TD-A06"],   # home facility: send hop 1, hops 2 and 3 seeded, receive the back-referral
    2: ["TD-A13", "TD-A15"],                       # middle hospital: receive hop 1, send hop 2 onward
    3: ["TD-A16", "TD-A17", "TD-A18", "TD-A20"],   # apex hospital: hops 1 and 2 seeded, receive hop 3, send the back-referral
}
UPDATES = {"TD-A07": "TD-A06", "TD-A14": "TD-A13", "TD-A19": "TD-A18", "TD-A21": "TD-A08", "TD-A22": "TD-A10"}   # update -> the referral whose Task it changes
VARIANTS = {"TD-A08": "TS2-11", "TD-A09": "L3-05", "TD-A10": "L4-11", "TD-A11": "TS1-16", "TD-A12": "TS0-07"}
STORY = [s for arc in ARCS.values() for s in arc] + list(UPDATES) + list(VARIANTS)
WORKFLOW_CS = "https://fhir.doh.gov.ph/pheref/CodeSystem/ereferral-workflow"
# Code systems of FHIR 4.0.1 (hl7.fhir.r4.core, hl7.terminology.r4 7.1.0) and the PHeReF workflow code system (ERefWorkflowCS at
# da85c90). ig/index.json lists value sets by URL only, so the codes of these systems are written here.
CODES = {
    "http://hl7.org/fhir/task-status": {"requested", "received", "accepted", "rejected", "cancelled", "completed"},
    "http://hl7.org/fhir/request-status": {"active", "revoked", "completed"},
    "http://hl7.org/fhir/encounter-status": {"finished"},
    "http://terminology.hl7.org/CodeSystem/v3-ActCode": {"AMB"},
    "http://terminology.hl7.org/CodeSystem/condition-category": {"encounter-diagnosis", "problem-list-item"},
    "http://terminology.hl7.org/CodeSystem/condition-ver-status": {"confirmed", "provisional"},
    "http://terminology.hl7.org/CodeSystem/observation-category": {"vital-signs", "laboratory"},
    "http://terminology.hl7.org/CodeSystem/iso-21089-lifecycle": {"verify"},
    WORKFLOW_CS: {"received", "accepted", "rejected", "referred-onward", "capacity-full", "onward-referral-request", "consultation-summary", "back-referral"},
}
VALUESET_CODES = {   # PHeReF value sets that Sections A and B narrow with `codes` (SNOMED CT; EReferralValueSets of PHeReF 0.2.0)
    "https://fhir.doh.gov.ph/pheref/ValueSet/referral-category": {"73770003", "440655000"},
    "https://fhir.doh.gov.ph/pheref/ValueSet/reason-for-referral-service-type": {"11429006", "165197003", "71388002", "3457005"},
    "https://fhir.doh.gov.ph/pheref/ValueSet/practitioner-role": {"158965000", "265937000", "309453006"},
}
CODED = {"ServiceRequest.category", "ServiceRequest.reasonCode", "ServiceRequest.priority", "ServiceRequest.status", "Condition.code",
         "Condition.category", "Observation.code", "Observation.category", "Procedure.code", "Task.status", "Task.businessStatus",
         "Task.statusReason", "Encounter.status", "Encounter.class", "DiagnosticReport.code", "Provenance.activity", "Condition.verificationStatus"}


def a_scenarios():
    return {s["id"]: s for s in load_testdata()["sections"]["A"]["scenarios"] if s["status"] == "active"}


def all_fields():
    """[(unit, key, field)] of every field and slot of every section."""
    out = []
    for doc in load_testdata()["sections"].values():
        out += [(uid, k, f) for uid, fields in check.td_units(doc) for k, f in fields.items()]
        out += [("slots", n, {"element": "", "gen": sl["gen"]}) for n, sl in (doc.get("slots") or {}).items()]
    return out


def test_the_registrant_sends_only_as_its_own_facility():
    for sid, s in a_scenarios().items():
        if s["awaits"] == "send":
            referring = s["fields"].get("facility.referring")
            assert referring is None, f"{sid}: the registrant sends as its own facility, so it has no facility.referring"
            assert not any(f["element"] == "Task.requester" for f in s["fields"].values()), sid
            assert not any("registry" in f["gen"] and f["element"] in ("Task.requester", "Encounter.serviceProvider")
                           for f in s["fields"].values()), sid


def test_a_hop_between_two_counterparts_is_seeded():
    td = load_testdata()
    assert td["identifiers"]["referral"]["sender_assigned"] is True
    seeded = {sid: s for sid, s in a_scenarios().items() if s["awaits"] == "none"}
    assert set(seeded) == {"TD-A04", "TD-A05", "TD-A16", "TD-A17"}, sorted(seeded)
    for sid, s in seeded.items():
        f = s["fields"]
        assert f["referral.identifier"]["gen"] == {"identifier": {"kind": "referral"}}, sid
        assert f["task.identifier"]["gen"] == {"identifier": {"kind": "referral"}}, sid
        assert f["facility.referring"]["gen"].get("same") or "registry" in f["facility.referring"]["gen"], sid
        assert "referral.performer" in f, sid       # both facilities are counterparts
    for sid, s in a_scenarios().items():            # a referral that the registrant gets comes from a counterpart
        if s["awaits"] == "receive":
            assert "registry" in s["fields"]["facility.referring"]["gen"] or "same" in s["fields"]["facility.referring"]["gen"], sid
            assert "referral.performer" not in s["fields"], f"{sid}: the receiver is the registrant, whose facility comes from its own system"


def test_in_each_arc_the_links_form_one_chain():
    # PHeReF 0.2.0: an onward referral replaces the previous one (TS1-T.04). ServiceRequest.basedOn is the back-referral link (D-009).
    a = a_scenarios()
    for n, arc in ARCS.items():
        assert not {"referral.based_on", "referral.replaces"} & set(a[arc[0]]["fields"]), arc[0]
        for prev, cur in zip(arc, arc[1:]):
            f = a[cur]["fields"]
            # a hop that the registrant sends has no identifier: a link to it resolves by the item tag in the chief complaint
            ref = f"{prev}:" + ("complaint.text" if a[prev]["awaits"] == "send" else "referral.identifier")
            back = "backref.final_diagnosis" in f
            key, element = ("referral.based_on", "ServiceRequest.basedOn") if back else ("referral.replaces", "ServiceRequest.replaces")
            assert f[key]["element"] == element and f[key]["gen"] == {"same": ref}, (n, cur)
            assert ("referral.replaces" if back else "referral.based_on") not in f, (n, cur)
            if back:
                assert f["encounter.based_on"]["element"] == "Encounter.basedOn" and f["encounter.based_on"]["gen"] == {"same": ref}, (n, cur)
            if "facility.referring" in f:           # a hop leaves from the facility that the previous hop addressed
                assert f["facility.referring"]["gen"] == {"same": f"{prev}:referral.performer"}, (n, cur)
    assert not any(f["element"] == "Task.partOf" for s in a.values() for f in s["fields"].values())   # PHeReF does not use Task.partOf
    for upd, target in UPDATES.items():             # an update, and the follow-up visit, point to the referral they belong to
        key = "encounter.based_on" if upd == "TD-A07" else "task.identifier"
        sent = a[target]["awaits"] == "send"                  # TD-A10 is sent by the registrant: its Task is found by the tag
        want = f"{target}:complaint.text" if sent else (f"{target}:referral.identifier" if upd == "TD-A07" else f"{target}:task.identifier")
        assert a[upd]["fields"][key]["gen"] == {"same": want}, upd


def test_the_back_referral_addresses_the_first_facility_of_the_arc():
    a = a_scenarios()
    pf = "https://fhir.doh.gov.ph/pheref/StructureDefinition/"
    for n in (1, 3):                                # arcs with a back-referral
        sid = ARCS[n][-1]
        back = a[sid]["fields"]
        for key in ("backref.final_diagnosis", "treatment.procedure", "treatment.note", "backref.follow_up"):   # TS4-02
            assert key in back, (n, key)
        assert back["profile.service_request"]["gen"]["const"] == pf + "ereferral-back-referral-service-request", sid
        assert back["profile.encounter"]["gen"]["const"] == pf + "ereferral-back-referral-encounter", sid
        assert back["backref.follow_up"]["element"] == "ServiceRequest.patientInstruction", sid          # BREF-22, BREF-29 to BREF-31
        assert back["backref.final_status"]["gen"]["const"]["code"] == "confirmed", sid                 # BREF-18
        assert back["task.code"]["gen"]["const"]["code"] == "back-referral", sid                          # the Task of a back-referral
        prev = ARCS[n][-2]                          # the back-referral closes the forward referral that it answers
        assert back["forward.task"]["gen"] == {"same": f"{prev}:task.identifier"}, sid
        assert back["forward.status_completed"]["gen"]["const"]["code"] == "completed", sid
        assert back["forward.output"]["element"] == "Task.output.value[x]", sid
        first = a[ARCS[n][0]]["fields"]
        if n == 1:                                  # the registrant is the first facility: it gets the back-referral
            assert "facility.referring" not in first and "referral.performer" not in back
            assert a[sid]["awaits"] == "receive"
        else:                                       # the first facility is a counterpart: the registrant addresses it
            assert back["referral.performer"]["gen"] == {"same": f"{ARCS[n][0]}:facility.referring"}
            assert first["facility.referring"]["gen"].get("registry"), "the first facility is an NHFR test facility"
            assert a[sid]["awaits"] == "send"
    assert "backref.final_diagnosis" not in a[ARCS[2][-1]]["fields"]      # arc 2 has no back-referral
    assert [k for k in a["TD-A07"]["fields"] if k.startswith("task.status_")] == ["task.status_received"]   # BREF-34: received only


def test_every_registrant_action_is_covered():
    a = a_scenarios()
    def has(awaits, key=None, absent=()):
        return [sid for sid, s in a.items() if s["awaits"] == awaits and (key is None or key in s["fields"])
                and not set(absent) & set(s["fields"])]
    linked = ("referral.based_on", "referral.replaces")
    assert has("send", absent=linked), "send the first referral"
    assert has("receive", absent=linked), "receive a referral"
    assert has("send", key="referral.replaces"), "send an onward referral that replaces the previous one"
    assert has("send", key="backref.final_diagnosis"), "send the back-referral"
    assert has("receive", key="backref.final_diagnosis"), "receive the back-referral"
    assert has("update"), "change the status of a Task"
    assert set(UPDATES) <= set(has("update")), "an update scenario awaits update"
    assert "task.status_rejected" in a["TD-A14"]["fields"], "the registrant forwards a referral (TS1-T.04)"


def test_every_arc_tells_the_clinical_story():
    a = a_scenarios()
    need = ["referral.authored", "referral.reason", "complaint.text", "impression.code", "encounter.start", "encounter.end",
            "vitals.bp_systolic", "vitals.heart_rate", "treatment.procedure", "signature.recorded"]
    want = {1: {"requested", "received", "rejected", "accepted", "completed"}, 2: {"requested", "received", "rejected", "accepted"},
            3: {"requested", "received", "rejected", "accepted", "completed"}}
    for n, arc in ARCS.items():
        for sid in arc:
            f = a[sid]["fields"]
            assert all(k in f for k in need), (sid, [k for k in need if k not in f])
        steps = list(arc) + [u for u, t in UPDATES.items() if t in arc]
        statuses = {v["gen"]["const"]["code"] for sid in steps for k, v in a[sid]["fields"].items()
                    if k.startswith(("task.status_", "forward.status_"))}
        assert want[n] <= statuses, (n, statuses)
    for sid, s in a.items():                       # PHeReF 0.2.0: a forward to another facility is rejected + referred-onward
        f = s["fields"]
        if "task.business_status" in f:
            assert f["task.business_status"]["gen"]["const"]["code"] == "referred-onward", sid
            assert "task.status_rejected" in f and "task.status_completed" not in f and "task.output_text" not in f, sid
    assert "lab.report_form" in a["TD-A03"]["fields"] and sum("lab.report_form" in s["fields"] for s in a.values()) == 1   # one lab PDF, in hop 1 of arc 1
    patients = [a[arc[0]]["fields"]["patient.philsys"]["gen"] for arc in ARCS.values()]
    assert all("identifier" in g for g in patients) and len(patients) == 3      # each arc has its own patient


def test_variants_are_tied_to_their_criteria():
    a = a_scenarios()
    for sid, crit in VARIANTS.items():
        assert any(x == crit or x.startswith(crit + ".") for x in a[sid]["exercises"]), (sid, crit)
    assert a["TD-A08"]["awaits"] == "receive" and a["TD-A21"]["awaits"] == "update"     # the registrant gets it, then rejects it
    assert a["TD-A09"]["awaits"] == "send" and a["TD-A10"]["awaits"] == "send" and a["TD-A22"]["awaits"] == "update"
    assert a["TD-A11"]["fields"]["patient.philsys"]["gen"] == {"same": "TD-A03:patient.philsys"}      # a returning patient is the same Patient
    assert a["TD-A12"]["fields"]["identity.event"]["gen"]["const"]["code"] == "verify"                # a recorded event, no live service
    for sid in VARIANTS:
        assert "facility.referring" not in a[sid]["fields"] or a[sid]["awaits"] != "send", sid


def test_every_resource_declares_its_profile():
    index = check.testdata_context()["index"]
    profiles = {u: p["type"] for ig in index.values() for u, p in ig["profiles"].items()}
    for sid in STORY:
        fields = a_scenarios()[sid]["fields"]
        metas = {k: f for k, f in fields.items() if f["element"].endswith(".meta")}
        assert metas, sid
        for k, f in metas.items():
            url = f["gen"]["const"]
            assert profiles.get(url) == f["element"].split(".")[0], (sid, k, url)
        used = {f["element"].split(".")[0] for f in fields.values() if "." in f["element"]}
        declared = {f["element"].split(".")[0] for f in metas.values()}
        assert used <= declared, (sid, sorted(used - declared))


def test_every_code_resolves():
    index = check.testdata_context()["index"]
    valuesets = {u for ig in index.values() for u in ig["valuesets"]}
    src07 = next(e for e in check.load_yaml(ROOT / "registers" / "sources.yaml")["entries"] if e["ref"] == "SRC-07")
    loinc = set(re.findall(r"\b[0-9]{1,5}-[0-9]\b", src07["what_the_system_must_use"])) | {"11502-2"}   # SRC-07 and LOINC "Laboratory report"
    for unit, key, f in all_fields():
        gen, where = f["gen"], f"{unit}: {key}"
        if f["element"] in CODED:
            assert not {"text", "name"} & set(gen), f"{where} is a coded element and MUST NOT be text only"
        vs = gen.get("valueset")
        if vs:
            assert vs["url"] in valuesets or vs["url"].startswith("http://hl7.org/fhir/ValueSet/"), (where, vs["url"])
            if vs["url"] in VALUESET_CODES:
                assert set(vs.get("codes") or []) <= VALUESET_CODES[vs["url"]], (where, vs["codes"])
        const = gen.get("const")
        if isinstance(const, dict) and "system" in const:
            system, code = const["system"], const["code"]
            if system == "http://loinc.org":
                assert code in loinc, (where, code)
            elif system == "http://hl7.org/fhir/sid/icd-10":
                assert re.fullmatch(r"[A-Z][0-9]{2}(\.[0-9]{1,2})?", code), (where, code)
            elif system == "http://snomed.info/sct":
                assert re.fullmatch(r"[0-9]{6,18}", code), (where, code)
            else:
                assert code in CODES.get(system, ()), (where, system, code)
    assert len([1 for _, _, f in all_fields() if f["element"] in CODED]) > 100   # the clinical scenarios are coded, not text


def test_no_identifier_outside_its_range():
    td = load_testdata()
    kinds, fields = td["identifiers"], {(u, k): f for u, k, f in all_fields()}
    for (unit, key), f in fields.items():
        gen = f["gen"]
        if "identifier" in gen:
            assert gen["identifier"]["kind"] in kinds, (unit, key)
        if "same" in gen:   # a link to an identifier field points to an identifier field, and a literal number never appears
            ref = gen["same"]
            target = fields[tuple(ref.split(":"))] if ":" in ref else fields[(unit, ref)]
            assert target["gen"].get("identifier", {}).get("kind") in (None, *kinds), (unit, key)
        literal = r"\b[0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{4}\b|\b[0-9]{2}-[0-9]{9}-[0-9]\b|\b[0-9]{12,16}\b|\bTD[0-9A-Z]{6}\b"
        for text in re.findall(literal, json.dumps(gen.get("const", ""))):   # a literal identifier
            digits = text.replace("-", "")
            prefix = {"TD": "tag", "9990": "philsys", "9991": "philhealth"}.get(digits[:4]) or {"TD": "tag"}.get(text[:2])
            assert prefix and re.fullmatch(kinds[prefix]["pattern"], text), (unit, key, text)
    for kind, k in kinds.items():
        assert re.fullmatch(k["pattern"], k["example"]), kind


def test_the_patient_and_the_clock_are_rules_not_values():
    for unit, key, f in all_fields():
        if unit in STORY:
            varies = key.split(".")[0] in ("patient", "vitals") and not key.endswith(("_code", ".category"))
            if varies or key.endswith(("_at", ".authored", ".start", ".end")):
                assert "const" not in f["gen"], (unit, key)


ROW_FROM = {"TD-B01": "TD-A03", "TD-B02": "TD-A06", "TD-B03": "TD-A13", "TD-B04": "TD-A15", "TD-B05": "TD-A18", "TD-B06": "TD-A20",
            "TD-B07": "TD-A08", "TD-B08": "TD-A09", "TD-B09": "TD-A11", "TD-B10": "TD-A12"}


def test_section_b_counts_only_what_the_registrant_sends_or_gets():
    b, a = load_testdata()["sections"]["B"], a_scenarios()
    assert len(b["rows"]) == 10 and {r["id"] for r in b["rows"]} == set(ROW_FROM)
    for row in b["rows"]:
        awaits = a[ROW_FROM[row["id"]]]["awaits"]
        assert {"send": "outgoing", "receive": "incoming"}[awaits] == row["plan"]["direction"], row["id"]   # outgoing = send, incoming = receive
    chain = [r for r in b["rows"] if r["id"] in ("TD-B01", "TD-B02", "TD-B03", "TD-B04", "TD-B05", "TD-B06")]
    assert [r["plan"]["direction"] for r in chain] == ["outgoing", "incoming", "incoming", "outgoing", "incoming", "outgoing"]
    assert [r["plan"]["morbidity"] for r in b["rows"][:6]] == ["DM2_CIRC", "ATHERO", "DM2_CIRC", "PAD", "PAD", "PAD"]
    counts = next(e for e in b["expected"] if e["key"] == "by_direction")["value"]
    assert counts == {"outgoing": 6, "incoming": 4}
    for e in b["expected"]:
        if e["measure"] == "count" and e["key"] != "total_linelist":   # the total is the number of rows (L3-03)
            assert e["value"] not in (0, 10), e["key"]   # every count tells a right system from a wrong one
    assert {"top_morbidity", "tat_minutes"} <= {e["key"] for e in b["expected"]}
    assert next(e for e in b["expected"] if e["key"] == "top_morbidity")["exercises"] == ["L3-16.1", "L3-16.2", "L3-16.3", "L3-16.4"]


# ---- Timeline, identifiers and the `after` key
ITEM_GROUPS = ("referral", "task", "complaint")     # the fields of an item. A patient, a practitioner and the vital signs are not items.
ARC_TIMES = {   # the fields that use the action anchor: the steps that come after a registrant action
    "TD-A03": {"task.received_at", "task.rejected_at"},   # the counterpart receives and forwards after the registrant sends
    "TD-A04": "all", "TD-A05": "all", "TD-A06": "all", "TD-A07": "all",          # arc 1
    "TD-A14": "all", "TD-A15": "all",                                            # arc 2
    "TD-A19": "all", "TD-A20": "all",                                            # arc 3 (hops 1 and 2 are history, hop 3 arrives first)
    "TD-A09": {"task.received_at", "task.rejected_at"}, "TD-A10": set(), "TD-A11": {"task.received_at"}, "TD-A12": {"task.received_at"},
    "TD-A21": "all", "TD-A22": "all",
}


def seconds(d):
    """Seconds of an ISO 8601 duration such as -PT2H, P9D or PT10M."""
    m = re.fullmatch(r"(-?)P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", d)
    sign, days, hours, minutes, secs = m.groups()
    total = int(days or 0) * 86400 + int(hours or 0) * 3600 + int(minutes or 0) * 60 + int(secs or 0)
    return -total if sign else total


def times(fields):
    """{key: (anchor, low, high)} of every datetime gen of a scenario, in seconds."""
    out = {}
    for key, f in fields.items():
        g = f["gen"].get("datetime")
        if g:
            off = g.get("offset", "PT0S")
            lo, hi = (seconds(off[0]), seconds(off[1])) if isinstance(off, list) else (seconds(off), seconds(off))
            out[key] = (g["anchor"], lo, hi)
    return out


def test_no_registrant_typed_time_is_backdated_by_days():
    a = a_scenarios()
    for sid, s in a.items():
        if s["awaits"] == "send":
            for key, (anchor, lo, hi) in times(s["fields"]).items():
                assert max(abs(lo), abs(hi)) <= 86400, f"{sid}: {key} is {anchor} {lo}..{hi} s: a registrant-sent referral is not backdated by days"
    assert a["TD-A01"]["fields"]["referral.authored"]["gen"]["datetime"]["offset"] == ["-PT2H", "-PT10M"]       # the model for a typed time
    for sid in ("TD-A03", "TD-A09", "TD-A10"):                                       # the first registrant action of an arc is near the reveal
        for key in ("referral.authored", "encounter.start", "signature.recorded"):
            if key in a[sid]["fields"]:
                assert times(a[sid]["fields"])[key][0] == "reveal", (sid, key)


def test_every_step_after_a_registrant_action_uses_the_action_anchor():
    a = a_scenarios()
    for sid, which in ARC_TIMES.items():
        t = times(a[sid]["fields"])
        keys = set(t) if which == "all" else which
        assert keys <= set(t), (sid, keys - set(t))
        assert all(t[k][0] == "action" for k in keys), (sid, [k for k in keys if t[k][0] != "action"])
        if which != "all":                                                          # the rest of a first send is typed by the registrant
            assert all(t[k][0] == "reveal" for k in set(t) - keys), sid
        else:
            assert all(v[1] >= 0 for v in t.values()), sid                          # an action time is never earlier than the reveal
    for sid in ("TD-A13", "TD-A16", "TD-A17", "TD-A18", "TD-A08"):                   # history and the first arrival: before the first action
        assert all(v[0] == "reveal" for v in times(a[sid]["fields"]).values()), sid


def test_the_history_of_arc_3_is_in_order_and_is_the_only_history_in_days():
    a = a_scenarios()
    span = {sid: (min(v[1] for v in times(a[sid]["fields"]).values()), max(v[2] for v in times(a[sid]["fields"]).values())) for sid in ARCS[3][:3]}
    assert span["TD-A16"][1] <= span["TD-A17"][0] and span["TD-A17"][1] <= span["TD-A18"][0], span
    assert span["TD-A18"][1] <= 0                                                    # hop 3 arrives before the reveal moment
    assert span["TD-A16"][0] < -86400                                                # hop 1 is days in the past
    for sid, s in a.items():
        if sid not in ("TD-A16", "TD-A17"):
            for key, (anchor, lo, hi) in times(s["fields"]).items():
                assert min(lo, hi) >= -86400, (sid, key)                             # no other scenario is days in the past


def test_no_registrant_sent_scenario_has_an_identifier_gen():
    for sid, s in a_scenarios().items():
        if s["awaits"] == "send":
            for key in ("referral.identifier", "task.identifier"):
                assert key not in s["fields"], f"{sid}: the registrant's EMR assigns {key}"
            if sid not in ("TD-A01", "TD-A02"):
                assert s["fields"]["complaint.text"]["gen"]["text"]["with_tag"] is True, sid     # the tag stays in the chief complaint (TR-030)
        elif s["awaits"] in ("none", "receive") and sid not in ("TD-A01", "TD-A02"):
            assert s["fields"]["referral.identifier"]["gen"] == {"identifier": {"kind": "referral"}}, sid


def test_a_same_value_that_points_to_a_registrant_sent_item_has_an_after_key():
    a, found = a_scenarios(), 0
    for sid, s in a.items():
        pointed = set()
        for key, f in s["fields"].items():
            ref = f["gen"].get("same", "")
            if ":" in ref:
                target, tkey = ref.split(":")
                if a[target]["awaits"] == "send" and tkey.split(".")[0] in ITEM_GROUPS:
                    pointed.add(target)
        if pointed:
            found += 1
            assert pointed == {s.get("after")}, f"{sid}: a same value points to {sorted(pointed)}, after is {s.get('after')}"
    assert found >= 2 and a["TD-A04"]["after"] == "TD-A03" and a["TD-A22"]["after"] == "TD-A10"


def test_schema_accepts_the_action_anchor_and_the_after_key():
    doc = copy.deepcopy(EXAMPLE_A)
    doc["scenarios"][0]["fields"]["referral.authored"]["gen"] = {"datetime": {"anchor": "action", "offset": ["PT0S", "PT5M"]}}
    doc["scenarios"][0]["after"] = "TD-A01"
    assert not schema_errors(doc), [e.message for e in schema_errors(doc)]
    doc["scenarios"][0]["after"] = "TD-B01"
    assert schema_errors(doc)


def check_a(change):
    td = load_testdata()
    change({s["id"]: s for s in td["sections"]["A"]["scenarios"]})
    return errors_of_check(td)


def test_check_chronology_and_after_rules():
    def action_before_reveal(a):      # an action time is later than the reveal time
        a["TD-A03"]["invariants"].append({"before": ["task.received_at", "referral.authored"]})
    assert any("TD-A03: before [task.received_at, referral.authored]: an action time is later than a reveal time" in m
               for m in check_a(action_before_reveal))

    def negative_action(a):
        a["TD-A04"]["fields"]["encounter.start"]["gen"]["datetime"]["offset"] = ["-PT1H", "PT0S"]
    assert any("TD-A04: encounter.start: an action offset MUST NOT be negative" in m for m in check_a(negative_action))

    def backdated_after_action(a):    # a step after a registrant action cannot be in the past
        a["TD-A04"]["fields"]["referral.authored"]["gen"] = {"datetime": {"anchor": "reveal", "offset": ["-PT3H", "-PT2H"]}}
    assert any("TD-A04: referral.authored: this scenario comes after TD-A03, so every time MUST use the action anchor" in m
               for m in check_a(backdated_after_action))

    def no_after(a):
        del a["TD-A04"]["after"]
    assert any("TD-A04: a same value points to TD-A03, which the registrant sends, so the scenario MUST have after: TD-A03" in m
               for m in check_a(no_after))

    def bad_after(a):
        a["TD-A04"]["after"] = "TD-A99"
    assert any("TD-A04: after TD-A99 is not a scenario of Section A" in m for m in check_a(bad_after))

    def sent_identifier(a):
        a["TD-A03"]["fields"]["referral.identifier"] = {"element": "ServiceRequest.identifier", "gen": {"identifier": {"kind": "tag"}}}
    assert any("TD-A03: referral.identifier: the registrant's EMR assigns this identifier, so it MUST NOT have a generator" in m
               for m in check_a(sent_identifier))

    assert not errors_of_check(load_testdata())


AFTER_KEYS = {   # after: this scenario is due only when that scenario's step is done (a matched registrant transaction, or an ACHIEVE SHR write)
    "TD-A04": "TD-A03", "TD-A05": "TD-A04", "TD-A06": "TD-A05", "TD-A07": "TD-A06",       # arc 1
    "TD-A17": "TD-A16", "TD-A18": "TD-A17", "TD-A19": "TD-A18", "TD-A20": "TD-A19",       # arc 3
    "TD-A22": "TD-A10",                                                                      # variant
}


def test_after_keys_make_the_order_run_through_each_arc():
    a = a_scenarios()
    assert {sid: s["after"] for sid, s in a.items() if "after" in s} == AFTER_KEYS
    ids = list(a)
    for sid, target in AFTER_KEYS.items():
        assert ids.index(target) < ids.index(sid), (sid, target)        # an earlier scenario
    kinds = {a[t]["awaits"] for t in AFTER_KEYS.values()}
    assert {"send", "update", "none", "receive"} <= kinds               # after may name any kind of scenario


def test_a_scenario_that_points_to_a_step_with_after_has_after_too():
    def drop(sid):
        def change(a):
            del a[sid]["after"]
        return change
    for sid, target in (("TD-A05", "TD-A04"), ("TD-A06", "TD-A05"), ("TD-A07", "TD-A06"), ("TD-A19", "TD-A18"), ("TD-A20", "TD-A18")):
        want = f"{sid}: a same value points to {target}, which has an after key, so the scenario MUST have after"
        msgs = check_a(drop(sid))
        assert any(want in m for m in msgs), (sid, msgs)

    def points_to_an_update(a):                  # TD-A14 is a registrant update, so a scenario that points to it has after
        a["TD-A09"]["fields"]["task.part_of"] = {"element": "Task.partOf", "gen": {"same": "TD-A14:task.identifier"}}
    assert any("TD-A09: a same value points to TD-A14, which the registrant updates, so the scenario MUST have after" in m
               for m in check_a(points_to_an_update))


def test_after_may_name_a_none_or_receive_scenario_but_only_an_earlier_one():
    assert not errors_of_check(load_testdata())                  # TD-A05 after TD-A04 (none), TD-A18 after TD-A17 (none)

    def after_receive(a):                                        # an earlier receive scenario is accepted
        a["TD-A15"]["after"] = "TD-A13"
    assert not any("after" in m for m in check_a(after_receive)), check_a(after_receive)

    def after_later(a):
        a["TD-A05"]["after"] = "TD-A06"
    assert any("TD-A05: after TD-A06 is not an earlier scenario of Section A" in m for m in check_a(after_later))

    def after_self(a):
        a["TD-A05"]["after"] = "TD-A05"
    assert any("TD-A05: after TD-A05 is not an earlier scenario of Section A" in m for m in check_a(after_self))


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items()) if n.startswith("test_")]
    for t in tests:
        t()
    print(f"OK ({len(tests)} tests)")
