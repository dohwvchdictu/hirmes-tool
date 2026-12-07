# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pages of the web scorecard that run without a browser (needs Node.js).

    python tests/test_web.py
"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JS = ("const a=require(process.argv[1]);"
      "const out=a.verifyNotice(JSON.parse(process.argv[2]),process.argv[3]);console.log(JSON.stringify(out));")


def notice(meta: dict, hash_: str) -> str:
    r = subprocess.run(["node", "-e", JS, str(ROOT / "tool" / "app.js"), json.dumps(meta), hash_],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_verify_route_points_to_achieve():
    # the QR code of a printed proof-of-concept certificate opens #verify/<number>/<fingerprint>
    html = notice({"verify_url": "https://achieve.example/verify"}, "#verify/CHD-WV-2026-0001/0123456789ABCDEF")
    assert "https://achieve.example/verify" in html and "CHD-WV-2026-0001" in html, html
    assert "0123456789ABCDEF" not in html                      # the fingerprint belonged to the retired register
    assert "Verify certificate" in html
    # no address yet, no number, and a hostile number: the page still names the place and never throws or injects
    assert "ACHIEVE" in notice({}, "#verify")
    assert "<script>" not in notice({"verify_url": "https://achieve.example/verify"}, "#verify/%3Cscript%3E/x")


def built_site():
    """data.json and reference.json of a fresh build."""
    import sys
    import tempfile
    sys.path.insert(0, str(ROOT / "scripts"))
    from build_web import export
    with tempfile.TemporaryDirectory() as tmp:
        out = export(Path(tmp) / "site")
        return (json.loads((out / "data.json").read_text(encoding="utf-8")),
                json.loads((out / "reference.json").read_text(encoding="utf-8")))


LINK_JS = ("const on={addEventListener(){}};global.window=on;global.document=on;const Ref=require(process.argv[1]).Ref;const fs=require('fs');"
           "Ref.init(JSON.parse(fs.readFileSync(process.argv[2],'utf8')),JSON.parse(fs.readFileSync(process.argv[3],'utf8')));"
           "console.log(Ref.link(process.argv[4]));")


def linked(text: str) -> str:
    import tempfile
    data, ref = built_site()
    with tempfile.TemporaryDirectory() as tmp:
        d, r = Path(tmp) / "data.json", Path(tmp) / "reference.json"
        d.write_text(json.dumps(data), encoding="utf-8")
        r.write_text(json.dumps(ref), encoding="utf-8")
        run = subprocess.run(["node", "-e", LINK_JS, str(ROOT / "tool" / "reference.js"), str(d), str(r), text],
                             capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    return run.stdout


def test_data_dictionary_keys_are_a_register():
    _, ref = built_site()
    reg = next(r for r in ref["registers"] if r["key"] == "REQ")
    entries = {e["id"]: e for e in reg["entries"]}
    assert "REF-18" in entries and "BREF-34" in entries and len(entries) == 68       # the PHeReF 0.2.0 data dictionary
    assert entries["BREF-34"]["title"] == "Date Received by Destination Facility"
    assert "TS4-05" in entries["BREF-34"]["criteria"] and "TS1-T.04" in entries["REF-18"]["criteria"]
    assert {"REF-", "BREF-"} <= {p["prefix"] for p in ref["prefixes"]}


def test_bref_ref_and_ts4_ids_are_linked_in_criteria_text():
    html = linked("Change the Task to received (BREF-34); REF-18 is in TR-049 and TS4-05.3.")
    for ref in ('data-ref="r:BREF-34"', 'data-ref="r:REF-18"', 'data-ref="r:TR-049"', 'data-ref="c:TS4-05"'):
        assert ref in html, (ref, html)


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items()) if n.startswith("test_")]
    for t in tests:
        t()
    print(f"OK ({len(tests)} tests)")
