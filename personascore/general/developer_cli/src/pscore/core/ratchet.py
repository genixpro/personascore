"""Ratchets: quality checks that hold old code to its current count and new code to zero.

A strict check turned on over an existing codebase finds hundreds of problems at once. Fixing them all
before the check can gate would block everyone; ignoring them would let them grow. A ratchet records how
many findings each file has today, in the committed root file `quality-baseline.toml`:

    [ruff]
    "personascore/analysis/backend/engine.py" = 12

and from then on:

- a file may not have more findings of a check than its recorded count, and a file with no entry may have none;
- when a file has fewer findings than recorded, the count must be lowered (`pscore lint --tighten` does it),
  so the debt can only shrink;
- a count is never raised and a file is never added by hand. A whole check is recorded once, when it is
  introduced (`pscore analyze baseline`), and never re-recorded.

Counts are per file, not per finding, so moving code around within a file does not break the ratchet.
Two worktrees that lower the same count conflict on rebase; keep the smaller number.

The data-access rule (`dataaccess.py`) is the older, hand-written ratchet this module generalises.
"""

from __future__ import annotations

import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

BASELINE_FILE = "quality-baseline.toml"
HEADER = """\
# Quality ratchets (CONTRIBUTING.md). Each table is one check; each line is a file and the number
# of findings it may still have. Counts only go down: `pscore lint --tighten` lowers them after you fix code.
# Never add a file or raise a number by hand. On a rebase conflict, keep the smaller number.
"""
# At most 15 findings are listed per file in a problem message; the count says how many more there are.
MAX_SHOWN = 15


@dataclass(frozen=True)
class Finding:
    """One problem a check found: where it is and what it is."""

    check: str
    path: str
    line: int
    rule: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.rule} {self.message}"


@dataclass(frozen=True)
class Problem:
    """One way a check's findings disagree with its baseline."""

    check: str
    path: str
    message: str
    grew: bool

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


Baseline = dict[str, dict[str, int]]


def load(root: Path) -> Baseline:
    """Every check's recorded counts: check -> path -> allowed findings. A missing file means no baselines."""
    path = root / BASELINE_FILE
    if not path.exists():
        return {}
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    # Only tables are checks; a stray top-level key is ignored rather than crashing every lint run.
    return {
        str(check): {str(p): int(n) for p, n in table.items()} for check, table in data.items() if isinstance(table, dict)
    }


def save(root: Path, baseline: Baseline) -> None:
    """Write the baseline file: checks and paths sorted, zero counts dropped.

    A check with no findings keeps its (empty) table, which records that it has been introduced and is clean.
    """
    lines = [HEADER]
    for check in sorted(baseline):
        # Zero counts are dropped (a file with no entry may have no findings anyway), so fixed files leave the file.
        # Sorting makes the output deterministic, so diffs and rebase conflicts stay minimal.
        counts = {p: n for p, n in baseline[check].items() if n > 0}
        lines.append(f"\n[{_key(check)}]\n")
        lines.extend(f"{_key(p)} = {counts[p]}\n" for p in sorted(counts))
    (root / BASELINE_FILE).write_text("".join(lines), encoding="utf-8")


def _key(text: str) -> str:
    """A TOML key: bare when it can be, quoted otherwise."""
    # Bare keys keep check names readable (`[ruff]`); file paths contain "/" and ".", so they are always quoted.
    if text and all(c.isalnum() or c in "-_" for c in text):
        return text
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def counts(findings: list[Finding]) -> dict[str, int]:
    """Findings per file."""
    return dict(Counter(f.path for f in findings))


def problems(check: str, findings: list[Finding], allowed: dict[str, int]) -> list[Problem]:
    """Where `findings` of one check break its ratchet `allowed`: files that grew, and counts to lower."""
    have = counts(findings)
    out: list[Problem] = []
    for path in sorted(have):
        # A file without an entry is new code, which must have no findings.
        limit = allowed.get(path, 0)
        if have[path] > limit:
            shown = [f for f in findings if f.path == path][:MAX_SHOWN]
            more = have[path] - len(shown)
            detail = "".join(f"\n    {f.line}: {f.rule} {f.message}" for f in shown)
            if more:
                detail += f"\n    ... and {more} more"
            what = "new code must have none" if limit == 0 else f"{limit} allowed by {BASELINE_FILE}"
            out.append(Problem(check, path, f"{have[path]} {check} finding(s), {what}:{detail}", grew=True))
    # A count that went down must be lowered in the baseline too, or the freed allowance could be used up again
    # by new findings in the same file.
    for path, limit in sorted(allowed.items()):
        now = have.get(path, 0)
        if now < limit:
            out.append(
                Problem(
                    check,
                    path,
                    f"down to {now} {check} finding(s) from {limit}: run `pscore lint --tighten` and commit "
                    f"{BASELINE_FILE} so the count cannot grow back",
                    grew=False,
                )
            )
    return out


def tighten(root: Path, check: str, findings: list[Finding]) -> list[str]:
    """Lower the check's recorded counts to what `findings` has; never raise one. Returns the paths changed."""
    baseline = load(root)
    allowed = baseline.get(check, {})
    have = counts(findings)
    changed = [p for p, n in allowed.items() if have.get(p, 0) < n]
    if changed:
        # min() never raises a count, even if `findings` has grown; and paths not in the baseline are never added.
        baseline[check] = {p: min(n, have.get(p, 0)) for p, n in allowed.items()}
        save(root, baseline)
    return sorted(changed)


def record(root: Path, check: str, findings: list[Finding]) -> int:
    """Record a new check's current counts. Refuses (ValueError) if the check already has a baseline."""
    baseline = load(root)
    # Re-recording would let anyone raise counts by re-running it; a check is recorded once, when introduced.
    if check in baseline:
        msg = f"{check} already has a baseline in {BASELINE_FILE}; counts may only be lowered (`pscore lint --tighten`)"
        raise ValueError(msg)
    baseline[check] = counts(findings)
    save(root, baseline)
    return sum(baseline[check].values())
