# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""The publishing script builds each ref with that ref's own scripts.

    python tests/test_publish.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import publish  # noqa: E402


def steps_for(with_xlsx: bool) -> list[str]:
    """The commands (as text) for a ref whose scripts folder has, or has not, build_xlsx.py."""
    with tempfile.TemporaryDirectory() as t:
        wt, out = Path(t) / "src", Path(t) / "out"
        (wt / "scripts").mkdir(parents=True)
        (wt / "scripts" / "change_summary.py").write_text("", encoding="utf-8")
        if with_xlsx:
            (wt / "scripts" / "build_xlsx.py").write_text("", encoding="utf-8")
        return [" ".join(cmd) for cmd in publish.build_steps(wt, out, "v1.0.0", "tag", "0" * 40)]


def test_build_steps_follow_the_ref():
    old, new = steps_for(True), steps_for(False)
    assert any("scripts/build_xlsx.py" in s for s in old), old       # an old tag still gets its workbook
    assert not any("build_xlsx" in s for s in new), new              # a new ref builds without one
    for steps in (old, new):                                         # both still check, build the site and summarise
        assert any("scripts/check.py" in s for s in steps)
        assert any("scripts/build_web.py" in s for s in steps)
        assert any("scripts/change_summary.py" in s for s in steps)



def test_public_steps_build_only_the_public_site():
    with tempfile.TemporaryDirectory() as t:
        wt, out = Path(t) / "src", Path(t) / "out"
        (wt / "scripts").mkdir(parents=True)
        for f in ("change_summary.py", "build_xlsx.py"):
            (wt / "scripts" / f).write_text("", encoding="utf-8")
        steps = [" ".join(cmd) for cmd in publish.build_steps(wt, out, "v1.1.0", "tag", "0" * 40, public=True)]
    assert any("scripts/check.py" in s for s in steps)
    assert any("scripts/build_web.py" in s and s.endswith("--public") for s in steps), steps
    assert not any("build_xlsx" in s or "change_summary" in s for s in steps), steps


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items()) if n.startswith("test_")]
    for t in tests:
        t()
    print(f"OK ({len(tests)} tests)")
