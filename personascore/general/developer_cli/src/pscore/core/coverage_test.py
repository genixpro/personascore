"""Coverage is summed per unit without tests, and its floors fail real drops, tolerate noise and only rise."""

import json
from pathlib import Path

import pytest

from pscore.core import coverage
from pscore.core.coverage import UnitCoverage

# Coverage parsing and floors, on reports and floor files in tmp_path.
pytestmark = pytest.mark.unit


def test_both_reports_sum_per_unit_and_skip_tests(tmp_path: Path):
    """pytest-cov and Vitest summaries add up per <module>/<layer>; test files and the total line are ignored."""
    py = tmp_path / "py.json"
    py.write_text(
        json.dumps(
            {
                "files": {
                    "personascore/deals/backend/deal.py": {"summary": {"covered_lines": 8, "num_statements": 10}},
                    "personascore/deals/backend/deal_test.py": {"summary": {"covered_lines": 50, "num_statements": 50}},
                    "personascore/conftest.py": {"summary": {"covered_lines": 1, "num_statements": 9}},
                }
            }
        )
    )
    ts = tmp_path / "ts.json"
    ts.write_text(
        json.dumps(
            {
                "total": {"lines": {"covered": 999, "total": 999}},
                str(tmp_path / "personascore/deals/frontend/A.tsx"): {"lines": {"covered": 3, "total": 4}},
                str(tmp_path / "personascore/deals/frontend/A_test.tsx"): {"lines": {"covered": 9, "total": 9}},
            }
        )
    )
    measured = coverage.parse(py, ts, tmp_path)
    assert measured == {
        "deals/backend": UnitCoverage(8, 10),
        "deals/frontend": UnitCoverage(3, 4),
    }, f"unexpected per-unit coverage: {measured}"


def test_files_lists_app_files_with_the_most_uncovered_lines_first(tmp_path: Path):
    """Per-file coverage from both reports, tests left out, ordered by uncovered lines so the biggest gaps lead."""
    py = tmp_path / "py.json"
    py.write_text(
        json.dumps(
            {
                "files": {
                    "personascore/deals/backend/deal.py": {"summary": {"covered_lines": 8, "num_statements": 10}},
                    "personascore/deals/backend/deal_test.py": {"summary": {"covered_lines": 1, "num_statements": 50}},
                }
            }
        )
    )
    ts = tmp_path / "ts.json"
    ts.write_text(
        json.dumps(
            {
                "total": {"lines": {"covered": 1, "total": 999}},
                str(tmp_path / "personascore/deals/frontend/A.tsx"): {"lines": {"covered": 10, "total": 40}},
                str(tmp_path / "personascore/deals/frontend/Full.tsx"): {"lines": {"covered": 5, "total": 5}},
            }
        )
    )
    files = coverage.parse_files(py, ts, tmp_path)
    assert list(files) == [
        "personascore/deals/frontend/A.tsx",
        "personascore/deals/backend/deal.py",
        "personascore/deals/frontend/Full.tsx",
    ], f"expected app files only, most uncovered lines first, got {list(files)}"
    assert files["personascore/deals/frontend/A.tsx"] == UnitCoverage(10, 40), f"unexpected numbers: {files}"


def test_a_real_drop_fails_and_noise_does_not():
    """Falling more than the tolerance below the floor fails; a dip within it passes."""
    floors = {"a/backend": 90.0}
    within = {"a/backend": UnitCoverage(896, 1000)}  # 89.6%: 0.4 below
    assert coverage.problems(within, floors) == [], "a dip within the tolerance must pass"
    below = {"a/backend": UnitCoverage(890, 1000)}  # 89.0%: 1.0 below
    found = coverage.problems(below, floors)
    assert len(found) == 1, f"expected one problem, got {found}"
    assert "fell to 89.0% from a floor of 90.0%" in found[0], f"expected the drop in the message, got {found}"


def test_a_unit_with_a_floor_must_still_be_measured():
    """A floor whose unit produced no coverage at all is reported, so a broken coverage run cannot pass silently."""
    found = coverage.problems({}, {"a/backend": 50.0})
    assert len(found) == 1, f"expected the missing unit reported, got {found}"
    assert "no coverage was measured" in found[0], f"unexpected message: {found}"


def test_tighten_raises_and_records_but_never_lowers(tmp_path: Path):
    """Floors rise to the measured level (rounded down), new units are recorded, and a lower run changes nothing."""
    coverage.save_floors(tmp_path, {"a/backend": 80.0, "b/frontend": 95.0})
    measured = {
        "a/backend": UnitCoverage(8567, 10000),  # 85.67% -> 85.6
        "b/frontend": UnitCoverage(90, 100),  # 90% is lower than its floor
        "c/backend": UnitCoverage(1, 2),  # new unit
    }
    changed = coverage.tighten(tmp_path, measured)
    assert changed == {"a/backend": (80.0, 85.6), "c/backend": (None, 50.0)}, f"unexpected changes: {changed}"
    assert coverage.load_floors(tmp_path) == {"a/backend": 85.6, "b/frontend": 95.0, "c/backend": 50.0}, (
        "b/frontend's floor must not be lowered"
    )


def test_the_run_that_sets_a_floor_always_meets_it():
    """Rounding down means a just-tightened floor never fails its own measurement."""
    for covered, lines in [(2, 3), (1, 7), (9999, 10000), (5, 5)]:
        now = UnitCoverage(covered, lines)
        floor = coverage.floor_for(now.percent)
        assert floor <= now.percent, f"floor {floor} is above the measured {now.percent} for {covered}/{lines}"


def test_suggestions_name_units_that_rose_noticeably_or_have_no_floor():
    """A rise of at least SUGGEST_ABOVE points, or a unit with no floor, is worth tightening; a small rise is not."""
    floors = {"a/backend": 80.0, "b/backend": 80.0}
    measured = {
        "a/backend": UnitCoverage(805, 1000),
        "b/backend": UnitCoverage(830, 1000),
        "c/backend": UnitCoverage(1, 1),
    }
    assert coverage.raisable(measured, floors) == {"b/backend": 83.0, "c/backend": 100.0}, "unexpected suggestions"


def test_frontend_coverage_counts_every_web_source_file(tmp_path):
    """The Vitest include glob covers every module's frontend folder, and tests and generated files are excluded."""
    args = coverage.frontend_coverage_args(tmp_path)
    assert "--coverage.include=personascore/**/frontend/**/*.{ts,tsx}" in args, f"expected every frontend folder: {args}"
    assert "--coverage.exclude=**/*_test.{ts,tsx}" in args, "tests must not count as covered code"
    assert "--coverage.exclude=**/*.gen.ts" in args, "generated files must not count"
    assert "--coverage.exclude=**/*.examples.tsx" in args, "the UI gallery's development-only examples must not count"
