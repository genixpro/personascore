"""Ratchets hold each file to its recorded count, new files to zero, and only ever let counts go down."""

from pathlib import Path

import pytest

from pscore.core import ratchet
from pscore.core.ratchet import Finding

# Ratchet counts, with baseline files in tmp_path.
pytestmark = pytest.mark.unit


def found(path: str, n: int, check: str = "ruff") -> list[Finding]:
    return [Finding(check, path, i + 1, "X1", f"problem {i}") for i in range(n)]


def test_a_file_at_its_count_passes_and_one_more_fails():
    """The recorded count is a ceiling: equal passes, above fails and lists the findings."""
    allowed = {"a.py": 2}
    assert ratchet.problems("ruff", found("a.py", 2), allowed) == [], "a file at its count must pass"
    out = ratchet.problems("ruff", found("a.py", 3), allowed)
    assert len(out) == 1, f"expected one problem for a.py, got {out}"
    assert out[0].grew, "a count above the baseline must be reported as growth"
    assert "3 ruff finding(s), 2 allowed" in out[0].message, f"expected the counts in the message, got {out[0]}"
    assert "3: X1 problem 2" in out[0].message, f"expected the findings listed, got {out[0]}"


def test_a_file_without_an_entry_must_be_clean():
    """New code is held to zero: a file with no baseline entry fails on its first finding."""
    out = ratchet.problems("ruff", found("new.py", 1), {})
    assert [p.path for p in out] == ["new.py"], f"expected new.py to fail, got {out}"
    assert "new code must have none" in out[0].message, f"expected the zero-tolerance wording, got {out[0]}"


def test_a_lower_count_must_be_written_back():
    """When a file improves, the check fails until the baseline is tightened, so the debt cannot regrow."""
    out = ratchet.problems("ruff", found("a.py", 1), {"a.py": 3, "gone.py": 2})
    assert {p.path for p in out} == {"a.py", "gone.py"}, f"expected both improved files reported, got {out}"
    assert not any(p.grew for p in out), "improvements must not be reported as growth"
    assert all("--tighten" in p.message for p in out), f"expected the tighten hint, got {out}"


def test_tighten_lowers_counts_and_never_raises_or_adds(tmp_path: Path):
    """Tighten writes the lower counts, drops clean files, and leaves grown or unlisted files alone."""
    ratchet.save(tmp_path, {"ruff": {"a.py": 3, "b.py": 1, "c.py": 2}, "other": {"x.py": 5}})
    findings = found("a.py", 1) + found("c.py", 4) + found("new.py", 2)
    changed = ratchet.tighten(tmp_path, "ruff", findings)
    assert changed == ["a.py", "b.py"], f"expected a.py and b.py tightened, got {changed}"
    after = ratchet.load(tmp_path)
    assert after["ruff"] == {"a.py": 1, "c.py": 2}, f"expected a lowered, b dropped, c unchanged, got {after['ruff']}"
    assert after["other"] == {"x.py": 5}, "tightening one check must not touch another"


def test_record_seeds_a_new_check_once(tmp_path: Path):
    """A check is recorded once when introduced; recording it again is refused."""
    total = ratchet.record(tmp_path, "ruff", found("a.py", 2) + found("b.py", 1))
    assert total == 3, f"expected 3 findings recorded, got {total}"
    assert ratchet.load(tmp_path) == {"ruff": {"a.py": 2, "b.py": 1}}, "recorded counts must round-trip"
    with pytest.raises(ValueError, match="already has a baseline"):
        ratchet.record(tmp_path, "ruff", found("a.py", 9))


def test_a_clean_check_keeps_its_table(tmp_path: Path):
    """Recording a check with no findings still marks it as introduced, so it cannot be recorded again later."""
    ratchet.record(tmp_path, "docs", [])
    assert ratchet.load(tmp_path) == {"docs": {}}, "an empty check must keep its table"


def test_paths_with_slashes_and_quotes_round_trip(tmp_path: Path):
    """Keys are quoted as TOML needs, so any repository path survives a save and load."""
    weird = {"personascore/a b/c.py": 1, 'q"uote.py': 2}
    ratchet.save(tmp_path, {"ruff": weird})
    assert ratchet.load(tmp_path) == {"ruff": weird}, "quoted keys must load back unchanged"
