"""Test coverage per module and layer, and the floors it may not fall below.

`pscore check` runs both test suites with coverage on (pytest-cov for the backend, Vitest's V8 provider for
the web app) and sums covered lines per unit: one module's layer, such as `documents/backend`
(`imports.unit`). Tests and test helpers are not counted.

Each unit has a floor in the committed root file `coverage-floor.toml`:

    [floors]
    "documents/backend" = 92.1

The floors are a ratchet that only goes up:

- a unit fails when its coverage falls more than TOLERANCE percentage points below its floor. The margin
  absorbs run-to-run noise (a timing-dependent branch, a retry path), not real drops;
- when coverage rises, nothing fails, because coverage rises in normal work, but `pscore check` says so,
  and `pscore check --tighten` raises the floors to the new level.
  Floors are never lowered by a command, and must never be lowered by hand;
- a unit with no floor yet (a new module) is not checked until a tighten records it.

Floors are kept at one decimal, rounded down, so a tightened floor is always met by the run that set it.
"""

from __future__ import annotations

import json
import math
import tomllib
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from pscore.core import imports

FLOOR_FILE = "coverage-floor.toml"
TOLERANCE = 0.5
SUGGEST_ABOVE = 1.0
HEADER = """\
# Test coverage floors per module and layer, in percent of lines (CONTRIBUTING.md). `pscore check`
# fails when a unit falls more than 0.5 points below its floor. Floors only go up: `pscore check --tighten` raises
# them after you add tests. Never lower one by hand. On a rebase conflict, keep the larger number.
"""


@dataclass(frozen=True)
class UnitCoverage:
    """Covered and coverable lines in one unit."""

    covered: int
    lines: int

    @property
    def percent(self) -> float:
        """Line coverage in percent; a unit with nothing to cover counts as fully covered."""
        return 100.0 * self.covered / self.lines if self.lines else 100.0


Coverage = dict[str, UnitCoverage]


def _counted(path: str) -> str | None:
    """The unit a repository-relative source path counts towards, or None for tests and files outside units."""
    if imports.TEST_NAME.search(PurePosixPath(path).name):
        return None
    return imports.unit(path)


def _rel(path: str, root: Path) -> str:
    p = Path(path)
    return p.relative_to(root).as_posix() if p.is_absolute() else PurePosixPath(path).as_posix()


def _app_files(py_json: Path | None, ts_summary: Path | None, root: Path) -> dict[str, UnitCoverage]:
    """Coverage per counted app file (repository-relative path) from both reports; either report may be missing."""
    files: dict[str, UnitCoverage] = {}
    if py_json is not None and py_json.exists():
        for path, data in json.loads(py_json.read_text(encoding="utf-8")).get("files", {}).items():
            rel = _rel(path, root)
            if _counted(rel):
                summary = data["summary"]
                files[rel] = UnitCoverage(int(summary["covered_lines"]), int(summary["num_statements"]))
    if ts_summary is not None and ts_summary.exists():
        for path, data in json.loads(ts_summary.read_text(encoding="utf-8")).items():
            # "total" is Vitest's own sum of every file, not a file.
            rel = "" if path == "total" else _rel(path, root)
            if rel and _counted(rel):
                files[rel] = UnitCoverage(int(data["lines"]["covered"]), int(data["lines"]["total"]))
    return files


def parse(py_json: Path | None, ts_summary: Path | None, root: Path) -> Coverage:
    """Coverage per unit from pytest-cov's JSON report and Vitest's json-summary report (either may be missing)."""
    sums: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for rel, file in _app_files(py_json, ts_summary, root).items():
        unit = _counted(rel)
        if unit:
            sums[unit][0] += file.covered
            sums[unit][1] += file.lines
    return {unit: UnitCoverage(c, t) for unit, (c, t) in sorted(sums.items())}


def parse_files(py_json: Path | None, ts_summary: Path | None, root: Path) -> dict[str, UnitCoverage]:
    """Coverage per app file, the files with the most uncovered lines first: where tests would add the most."""
    files = _app_files(py_json, ts_summary, root)
    # Ties broken by path, so the order is the same on every run.
    return dict(sorted(files.items(), key=lambda kv: (-(kv[1].lines - kv[1].covered), kv[0])))


def frontend_coverage_args(out: Path) -> list[str]:
    """Vitest options that measure every web source file, tested or not, and write a json-summary into `out`.

    The Vite config's root is the web app's entry folder, and Vitest only globs `coverage.include` under its
    root, so files of other modules that no test loads would silently drop out and overstate coverage.
    Running with the repository as the root makes the glob see every `frontend/` folder. Tests, test helpers,
    generated files and the UI kit gallery's `*.examples.tsx` fixtures (shown only on the development-only
    `/__ui` page, never in the release build) are not app code, so they do not count.
    """
    return [
        # V8 instrumentation makes simultaneous DOM suites CPU-intensive on a shared machine.
        "--maxWorkers=4",
        "--coverage.enabled",
        "--coverage.provider=v8",
        "--coverage.reporter=json-summary",
        f"--coverage.reportsDirectory={out}",
        "--coverage.include=personascore/**/frontend/**/*.{ts,tsx}",
        "--coverage.exclude=**/*_test.{ts,tsx}",
        "--coverage.exclude=**/*_testing.{ts,tsx}",
        "--coverage.exclude=**/*.examples.tsx",
        "--coverage.exclude=**/*.gen.ts",
        "--coverage.exclude=**/*.d.ts",
        "--coverage.exclude=**/node_modules/**",
    ]


def load_floors(root: Path) -> dict[str, float]:
    """The floors in coverage-floor.toml: unit -> percent. No file means no floors yet."""
    path = root / FLOOR_FILE
    if not path.exists():
        return {}
    table = tomllib.loads(path.read_text(encoding="utf-8")).get("floors", {})
    return {str(unit): float(value) for unit, value in table.items()}


def save_floors(root: Path, floors: dict[str, float]) -> None:
    """Write coverage-floor.toml, units sorted."""
    lines = [HEADER, "\n[floors]\n"]
    lines += [f'"{unit}" = {floors[unit]:.1f}\n' for unit in sorted(floors)]
    (root / FLOOR_FILE).write_text("".join(lines), encoding="utf-8")


def floor_for(percent: float) -> float:
    """The floor a measured percentage sets: one decimal, rounded down, so the measuring run always meets it."""
    return math.floor(percent * 10 + 1e-9) / 10


def problems(measured: Coverage, floors: dict[str, float]) -> list[str]:
    """Units whose coverage fell more than TOLERANCE below their floor, or that vanished while having one."""
    out: list[str] = []
    for unit, floor in sorted(floors.items()):
        now = measured.get(unit)
        if now is None:
            out.append(f"{unit}: has a {floor:.1f}% coverage floor but no coverage was measured for it")
        elif now.percent < floor - TOLERANCE:
            out.append(
                f"{unit}: coverage fell to {now.percent:.1f}% from a floor of {floor:.1f}% "
                f"({now.covered} of {now.lines} lines); add tests for the code you changed"
            )
    return out


def raisable(measured: Coverage, floors: dict[str, float]) -> dict[str, float]:
    """Units whose floor could rise noticeably (by SUGGEST_ABOVE or more), or that have no floor yet: unit -> new floor."""
    out: dict[str, float] = {}
    for unit, now in measured.items():
        new = floor_for(now.percent)
        if unit not in floors or new >= floors[unit] + SUGGEST_ABOVE:
            out[unit] = new
    return out


def tighten(root: Path, measured: Coverage) -> dict[str, tuple[float | None, float]]:
    """Raise floors to what `measured` shows, and record new units; never lower one. Returns unit -> (old, new)."""
    floors = load_floors(root)
    changed: dict[str, tuple[float | None, float]] = {}
    for unit, now in measured.items():
        new = floor_for(now.percent)
        old = floors.get(unit)
        if old is None or new > old:
            floors[unit] = new
            changed[unit] = (old, new)
    if changed:
        save_floors(root, floors)
    return changed
