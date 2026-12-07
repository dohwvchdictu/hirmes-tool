# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""Content rules that follow the ACHIEVE prototype decisions (L0 text, pass marks, team rows).

    python tests/test_content_rules.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from common import ROOT, SCORING_FILE, load_yaml  # noqa: E402


def crit(cid):
    return load_yaml(ROOT / "criteria" / "L0" / f"{cid}.yaml")


def text_of(c):  # every user-facing string of a criterion
    parts = [c.get(k) or "" for k in ("title", "evidence", "developer_guide", "validator_guide")]
    return " ".join(parts + [s["text"] for s in c.get("sub_items") or []])


RETIRED_PHRASES = ["letter of application", "proof of authority", "facility types",
                   "integration (fhir) developer", "fhir integration developer"]  # Tasks 12 and 13 add to this list
SCANNED = ["registers/glossary.yaml", "docs/reference-guide/reference-guide.md"]

L0_FIXED = {  # id: (critical, weight, scoring, sub-item IDs): text tasks never change these
    "L0-01": ("yes", 2, "binary", []), "L0-02": ("yes", 2, "count", ["L0-02.1", "L0-02.2", "L0-02.3"]),
    "L0-03": ("yes", 2, "binary", []), "L0-04": ("yes", 2, "binary", []),
    "L0-05": ("no", 1, "count", ["L0-05.1", "L0-05.2", "L0-05.3"]),
}


def test_l0_01_is_the_application_form():
    t = text_of(crit("L0-01"))
    assert "LHIE-AF-L0" in t and "Head of the Office" in t and "Part D" in t


def test_l0_04_points_to_part_d_of_the_same_form():
    t = text_of(crit("L0-04"))
    assert "Part D" in t and "L0-01" in t
    assert "re-tested on IG version change" not in t  # a new IG version is a self-assessment (R1, R2)


def test_l0_scoring_and_ids_unchanged():
    for cid, (critical, weight, scoring, subs) in L0_FIXED.items():
        c = crit(cid)
        got = (c["critical"], c["weight"], c["scoring"], [s["id"] for s in c.get("sub_items") or []])
        assert got == (critical, weight, scoring, subs), f"{cid}: {got}"


def test_no_retired_phrases():
    hits = []
    for p in sorted((ROOT / "criteria").glob("*/*.yaml")):
        c = load_yaml(p)
        if c.get("status") == "active" and any(x in text_of(c).lower() for x in RETIRED_PHRASES):
            hits.append(str(p.relative_to(ROOT)))
    for rel in SCANNED:
        low = (ROOT / rel).read_text(encoding="utf-8").lower()
        hits += [f"{rel}: {x}" for x in RETIRED_PHRASES if x in low]
    assert not hits, hits


def test_l0_03_asks_for_a_system_description():
    t = text_of(crit("L0-03"))
    assert "system description" in t and "600 characters" in t


def test_contact_role_is_integration_developer():
    assert crit("L0-02")["sub_items"][1]["text"].startswith("Integration developer")
    assert crit("L0-05")["sub_items"][1]["text"].startswith("Integration developer")


def test_l0_05_accepts_a_meeting_or_a_response_letter():
    c = crit("L0-05")
    t = text_of(c)
    assert "virtual or face-to-face" in t and "response letter" in c["evidence"]
    assert all("response letter" in s["text"] for s in c["sub_items"])


def sheet(key):
    return next(x for x in load_yaml(ROOT / "criteria" / "sheets.yaml")["sheets"] if x["key"] == key)


def test_level2_pass_mark_is_100_percent_and_l4_is_75():
    th = load_yaml(SCORING_FILE)["thresholds"]
    assert (th["L2A"], th["L2B"], th["L2C"], th["L2D"]) == (1.0, 1.0, 1.0, 1.0)
    assert th["L4"] == 0.75


def test_thresholds_are_the_approved_policy():
    s = load_yaml(SCORING_FILE)
    rest = {k: v for k, v in s["thresholds"].items() if k not in ("L2A", "L2B", "L2C", "L2D")}
    assert rest == {"L0": 0.9, "L1": 0.85, "L3": 0.85, "L4": 0.75}
    p = s["policy"]          # approved by the Project Workstreams on 8 Dec 2026, with the L2D expansion of PHeReF 0.2.0
    assert p["status"] == "Approved" and p["approved_by"] and p["reference"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(p["date_approved"])), p["date_approved"]


def test_l2d_is_back_referral():
    assert sheet("L2D")["order"] == ["TS4-01", "TS4-02", "TS4-03", "TS4-04", "TS4-05"]
    for cid in sheet("L2D")["order"]:
        assert (ROOT / "criteria" / "L2D" / f"{cid}.yaml").exists()


def l2d(cid):
    return load_yaml(ROOT / "criteria" / "L2D" / f"{cid}.yaml")


def test_ts4_02_checks_every_back_referral_item_that_pheref_requires():
    # PHeReF 0.2.0 data dictionary rows marked Required: BREF-01, 02, 04, 05, 18, 19, 22, 29, 30, 31 (11, 14 and 34 are in TS4-01 and TS4-05)
    c = l2d("TS4-02")
    subs = {s["id"]: s for s in c["sub_items"]}
    want = {"TS4-02.1": "BREF-18", "TS4-02.2": "BREF-19", "TS4-02.3": "BREF-22", "TS4-02.4": "BREF-29", "TS4-02.5": "BREF-30",
            "TS4-02.6": "BREF-31", "TS4-02.7": "BREF-01", "TS4-02.8": "BREF-04"}
    assert list(subs) == list(want)
    for sid, ref in want.items():
        assert ref in subs[sid]["text"], (sid, ref)
    assert c["critical"] == "subs" and [s for s in subs if subs[s]["critical"]] == ["TS4-02.1", "TS4-02.5"]   # final diagnosis, follow-up date
    assert c["scoring"] == "count"


def test_ts4_04_and_ts4_05_cover_conformance_and_the_destination_side():
    c4, c5 = l2d("TS4-04"), l2d("TS4-05")
    assert c4["scoring"] == "binary" and c4["critical"] == "yes" and "ERefBackReferralServiceRequest" in c4["title"] + c4["developer_guide"]
    assert c5["scoring"] == "count" and c5["critical"] == "subs"
    subs = {s["id"]: s for s in c5["sub_items"]}
    assert list(subs) == ["TS4-05.1", "TS4-05.2", "TS4-05.3"] and subs["TS4-05.3"]["critical"] and "BREF-34" in subs["TS4-05.3"]["text"]
    assert "TD-A06" in c5["validator_guide"] and "TD-A20" in c4["validator_guide"]
    assert "TS4-05" in l2d("TS4-01")["validator_guide"]          # TS4-01 tests the sending side; TS4-05 the destination side


def test_security_and_exception_criteria_are_in_l4():
    found = sorted(p for p in (ROOT / "criteria").glob("*/*.yaml") if p.stem.startswith(("TEC-", "TS3-")))
    assert len(found) == 22, len(found)
    assert {p.parent.name for p in found} == {"L4"}
    assert set(sheet("L4")["order"]) >= {p.stem for p in found}
    assert sheet("L4")["order"][-4:] == ["L4-03", "L4-04", "L4-05", "L4-11"]


def test_back_referral_ids_are_moved_in_retired_legacy():
    retired = {r["id"]: r for r in load_yaml(ROOT / "criteria" / "retired-legacy.yaml")["retired"]}
    for old, new in {"L4-01": "TS4-01", "L4-02": "TS4-02", "L4-10": "TS4-03"}.items():
        assert retired[old]["action"] == "Moved" and retired[old]["replaced_by"] == new, old
        assert retired[old]["reason"]
        assert {"moved_from": old}.items() <= load_yaml(ROOT / "criteria" / "L2D" / f"{new}.yaml")["history"][0].items()   # kept as data


PROVENANCE = re.compile(r"moved from|connectathon issue|absorbs rev", re.I)   # ACHIEVE shows titles and sub-items to its users


def test_titles_guides_and_sub_items_carry_no_provenance_notes():
    hits = []
    for p in sorted((ROOT / "criteria").glob("*/*.yaml")):
        c = load_yaml(p)
        if c.get("status", "active") != "active":
            continue
        texts = [(k, c.get(k) or "") for k in ("title", "developer_guide", "validator_guide")]
        for where, text in texts + [(s["id"], s["text"]) for s in c.get("sub_items") or []]:
            if PROVENANCE.search(text):
                hits.append(f"{c['id']} {where}: {text}")
    assert not hits, hits
    sources = {cid: load_yaml(next((ROOT / "criteria").glob(f"*/{cid}.yaml"))).get("origin") or [] for cid in ("TS1-16", "TS2-13", "L1-03")}
    assert "connectathon-issue-8" in sources["TS1-16"] and "connectathon-issue-26" in sources["TS2-13"] and "connectathon-issue-3" in sources["L1-03"]


TEAM_KEYS = ["technical_lead", "validator_1", "validator_2", "validator_3", "administrator", "observer_1", "observer_2"]
SIGN_OFF = ["validator_1", "validator_2", "validator_3", "observer_1", "observer_2", "administrator", "technical_lead"]
ADMINISTRATOR_REQUIRED = False  # open question 6, decided 2 Dec 2026: optional


def team():
    doc = load_yaml(ROOT / "criteria" / "profile.yaml")
    return next(s["team"] for s in doc["sections"] if s.get("team"))


def test_team_keys_and_sign_off_order_unchanged():
    t = team()
    assert [r["key"] for r in t["roles"]] == TEAM_KEYS and t["sign_off"] == SIGN_OFF


def test_observer_rows_are_recorded_by_a_validator():
    roles = {r["key"]: r for r in team()["roles"]}
    assert roles["observer_1"].get("required") is True
    assert "no account" in roles["observer_1"]["help"] and "validator records" in roles["observer_1"]["help"]


def test_administrator_row_matches_decision():
    roles = {r["key"]: r for r in team()["roles"]}
    assert bool(roles["administrator"].get("required")) is ADMINISTRATOR_REQUIRED


if __name__ == "__main__":  # same runner as the other test scripts: prints "OK (<n> tests)"
    tests = [f for n, f in sorted(globals().items()) if n.startswith("test_")]
    for t in tests:
        t()
    print(f"OK ({len(tests)} tests)")
