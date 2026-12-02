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


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items()) if n.startswith("test_")]
    for t in tests:
        t()
    print(f"OK ({len(tests)} tests)")
