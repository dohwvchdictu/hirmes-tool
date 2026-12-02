# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""Score the answer sets of tests/scenarios.yaml with tool/scoring.js and compare every sheet and level
with the result recorded in the same file (`expected:`).

    python tests/test_scoring.py            # compare with the recorded results
    python tests/test_scoring.py --record   # write the results of scoring.js into `expected:`

Record again only when a scoring change is intended (a policy commit): the diff of `expected:` is the
change in the results. Needs Node.js. The answers come from `all` or from `seed` and `weights`.
"""
from __future__ import annotations

import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from build_web import export  # noqa: E402
from common import active, active_subs, load_criteria, load_sheets  # noqa: E402

SCENARIOS = ROOT / "tests" / "scenarios.yaml"
CHOICES = ["Met", "Not Met", "Not Tested", "N/A"]
TIER = ["Fully integrated", "Standalone - manual encoding", "Not Met", "Not Tested"]


def answer_slots():
    """[(sheet_key, id, is_tier)] in sheet order."""
    out = []
    criteria = load_criteria()
    for s in load_sheets():
        for c in active(criteria[s["key"]]):
            subs = active_subs(c)
            if subs:
                out += [(s["key"], x["id"], False) for x in subs]
            else:
                out.append((s["key"], c["id"], c["scoring"] == "tier"))
    return out


def make_answers(sc, slots):
    rnd = random.Random(sc.get("seed", 0))
    weights = sc.get("weights", [1, 1, 1, 1])
    ans = {}
    for _, i, tier in slots:
        if "all" in sc:
            v = sc["all"]
            if tier:
                v = {"Met": "Fully integrated", "N/A": "Not Met"}.get(v, v)
        else:
            v = rnd.choices(TIER if tier else CHOICES, weights=weights)[0]
        if v != "Not Tested":
            ans[i] = v
    return ans


def score_js(site: Path, answers: dict):
    js = (
        "const S=require(process.argv[1]);const d=require(process.argv[2]);const a=JSON.parse(process.argv[3]);"
        "const r=S.scoreAll(d,a);const o={sheets:{},gated:{},highest:r.highest};"
        "for(const k in r.sheets){const x=r.sheets[k];o.sheets[k]={score:Math.round(x.score*1e6)/1e6,criticalNotMet:x.criticalNotMet,"
        "notTested:x.notTested,status:x.status,total:x.total};}"
        "for(const l of r.levels){o.gated[l.key]=l.gated;}console.log(JSON.stringify(o));"
    )
    out = subprocess.run(["node", "-e", js, str(site / "scoring.js"), str(site / "data.json"), json.dumps(answers)],
                         capture_output=True, text=True, check=True, encoding="utf-8").stdout
    return json.loads(out)


def scenarios():
    return yaml.safe_load(SCENARIOS.read_text(encoding="utf-8"))["scenarios"]


def results():
    """{scenario name: result of scoring.js} for every scenario."""
    slots = answer_slots()
    with tempfile.TemporaryDirectory() as t:
        site = export(Path(t) / "site")
        return {sc["name"]: score_js(site, make_answers(sc, slots)) for sc in scenarios()}


def record():
    text = SCENARIOS.read_text(encoding="utf-8")
    header = text[:text.index("\nscenarios:")].rstrip("\n")
    if "`expected`" not in header:
        header += "\n# `expected` is the recorded result of tool/scoring.js: python tests/test_scoring.py --record."
    got, out = results(), [header, "scenarios:"]
    for sc in scenarios():
        out.append(f"  - name: {sc['name']}")
        out += [f"    {k}: {json.dumps(v)}" if k == "weights" else f"    {k}: {v}" for k, v in sc.items() if k not in ("name", "expected")]
        out.append(f"    expected: {json.dumps(got[sc['name']])}")
    SCENARIOS.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Recorded {len(got)} scenarios in {SCENARIOS.relative_to(ROOT)}")


def test_scoring_js_matches_recorded_results():
    got, bad = results(), []
    for sc in scenarios():
        want = sc.get("expected")
        if want != got[sc["name"]]:
            bad.append(f"{sc['name']}: recorded {want}, scoring.js gives {got[sc['name']]}")
    assert not bad, "\n".join(bad)
    return len(got)


if __name__ == "__main__":
    if "--record" in sys.argv:
        record()
    else:
        print(f"OK ({test_scoring_js_matches_recorded_results()} scenarios)")
