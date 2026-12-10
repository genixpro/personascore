"""The strict-typing rule: every app module is type-checked by basedpyright in strict mode.

Strict mode is switched on per file, by a `# pyright: strict` comment on the module's first line
(AGENTS.md, "Strict typing"). It is not set for the whole tree in pyproject.toml because the tests
are not held to it: test code builds documents and fakes loosely on purpose, and strict mode would flag thousands of
lines there. A per-file comment is easy to forget in a new module, so this rule requires it.

Which files: every `.py` file of the app (`personascore/`, not pscore's own project, which has its own config), except
tests (`*_test.py`, `conftest.py`) and test helpers (`*_testing.py`), which share the tests' looser standard.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

MARKER = "# pyright: strict"

# Dependency, build and cache folders hold no app code; developer_cli is pscore itself, type-checked by its own
# config; frontend folders hold no Python of ours.
SKIP_DIRS = frozenset({"node_modules", ".venv", "__pycache__", "dist", "frontend", "developer_cli"})


@dataclass(frozen=True)
class Problem:
    """A module that is not in strict mode."""

    path: str

    def __str__(self) -> str:
        return f"{self.path}: make `{MARKER}` the first line, then fix what strict mode finds"


def is_exempt(name: str) -> bool:
    """True for tests and test helpers, which are not held to strict mode."""
    return name.endswith(("_test.py", "_testing.py")) or name == "conftest.py"


def is_strict(source: str) -> bool:
    """True if the module's first line turns on strict mode. A file with no code at all needs nothing."""
    if not source.strip():
        return True
    return source.split("\n", 1)[0].strip() == MARKER


def problems(root: Path) -> list[Problem]:
    """Every app module under `root/personascore` that does not turn on strict mode, sorted by path."""
    app = root / "personascore"
    found: list[Problem] = []
    for path in sorted(app.rglob("*.py")):
        # Skip by folder relative to the app, so a worktree that itself sits under a skipped name still works.
        if SKIP_DIRS.intersection(path.relative_to(app).parts[:-1]) or is_exempt(path.name):
            continue
        if not is_strict(path.read_text(encoding="utf-8")):
            found.append(Problem(str(path.relative_to(root))))
    return found
