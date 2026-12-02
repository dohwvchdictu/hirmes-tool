# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""Content rules that follow the ACHIEVE prototype decisions (L0 text, pass marks, team rows).

    python tests/test_content_rules.py
"""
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


def test_open_thresholds_and_policy_status_unchanged():
    s = load_yaml(SCORING_FILE)
    rest = {k: v for k, v in s["thresholds"].items() if k not in ("L2A", "L2B", "L2C", "L2D")}
    assert rest == {"L0": 0.9, "L1": 0.85, "L3": 0.85, "L4": 0.75}
    assert s["policy"]["status"] == "Proposed"
    assert not s["policy"]["approved_by"] and not s["policy"]["reference"]  # the owner fills these in


def test_l2d_is_back_referral():
    assert sheet("L2D")["order"] == ["TS4-01", "TS4-02", "TS4-03"]
    for cid in sheet("L2D")["order"]:
        assert (ROOT / "criteria" / "L2D" / f"{cid}.yaml").exists()
        assert load_yaml(ROOT / "criteria" / "L2D" / f"{cid}.yaml")["title"].endswith(")")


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
        assert load_yaml(ROOT / "criteria" / "L2D" / f"{new}.yaml")["title"].endswith(f"(moved from {old})")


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
