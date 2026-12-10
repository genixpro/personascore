"""Which tests a change could break: the risk-based file selection behind `pscore test --changed/--affected`.

Two depths, used by the run policy's profiles (test-tags.toml, CONTRIBUTING.md):

- **changed**: the tests that sit beside a changed file (`x.py` -> `x_test.py`, `x_<aspect>_test.py`), and changed
  test files themselves. What you run in the red/green loop.
- **affected**: the changed tests plus every test that imports a changed file, directly or through other files,
  in the import graph (`imports.py` for the app; the same resolution over `pscore.*` for the CLI). What you run
  before a commit.

Some changes reach tests without an import, so they escalate instead:

- a conftest, a runner's configuration, a lockfile or test-tags.toml can change any test of its suite, so that
  whole suite is selected;
- a file that is not code (docs, tokens, the product design YAML) can change the outcome of the tests that read
  the repository: those tagged `policy`, `sync` or `snapshot` are added, in every suite.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from pscore.core import imports, testscan
from pscore.core.testscan import Suite

CLI_ROOT = "personascore/general/developer_cli/"
CLI_SRC = CLI_ROOT + "src/"
# Changes that can alter any test of a suite without being imported by it.
SUITE_WIDE: dict[Suite, tuple[str, ...]] = {
    Suite.backend: ("personascore/conftest.py", "pyproject.toml", "uv.lock", "test-tags.toml"),
    Suite.frontend: (
        "personascore/general/frontend/vite.config.ts",
        "package.json",
        "pnpm-lock.yaml",
        "tsconfig.json",
        "test-tags.toml",
    ),
    Suite.cli: (
        CLI_SRC + "pscore/conftest.py",
        CLI_ROOT + "pyproject.toml",
        CLI_ROOT + "uv.lock",
        "test-tags.toml",
    ),
}
CODE_SUFFIXES = (".py", ".ts", ".tsx")
# Tests that read the repository rather than import it (their kind tags, test-tags.toml).
REPO_READING_KINDS = frozenset({"policy", "sync", "snapshot"})


@dataclass
class Selection:
    """Per suite: every test (`whole`) or the listed test files (repository-relative)."""

    whole: set[Suite] = field(default_factory=set[Suite])
    files: dict[Suite, set[str]] = field(default_factory=lambda: defaultdict(set))
    reasons: list[str] = field(default_factory=list[str])

    def suites(self) -> set[Suite]:
        """The suites with anything selected."""
        return self.whole | {s for s, f in self.files.items() if f}


def _cli_edges(root: Path) -> list[imports.Edge]:
    """Imports between the CLI's own files (`pscore.*`), resolved like the app's `personascore.*` in imports.py."""
    src = root / CLI_SRC
    files = sorted(p for p in src.rglob("*.py") if "__pycache__" not in p.parts)
    known = {p.relative_to(root).as_posix() for p in files}
    edges: list[imports.Edge] = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Import | ast.ImportFrom):
                continue
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif node.module and node.level == 0:
                names = [f"{node.module}.{a.name}" for a in node.names]
            for name in names:
                parts = name.split(".")
                if parts[0] != "pscore":
                    continue
                # Longest dotted prefix that is a known file, as imports._python_target does for the app.
                while parts:
                    base = CLI_SRC + "/".join(parts)
                    target = next((c for c in (f"{base}.py", f"{base}/__init__.py") if c in known), None)
                    if target:
                        if target != rel:
                            edges.append(imports.Edge(rel, target, node.lineno))
                        break
                    parts = parts[:-1]
    return edges


def _beside(path: str, tests: set[str]) -> set[str]:
    """The test files that test `path` by name: `x_test.ext` or `x_<aspect>_test.ext` in the same folder."""
    p = PurePosixPath(path)
    folder = str(p.parent)
    stem = p.stem
    out: set[str] = set()
    for test in tests:
        t = PurePosixPath(test)
        if str(t.parent) == folder and (t.stem == f"{stem}_test" or t.stem.startswith(f"{stem}_")):
            out.add(test)
    return out


def _dependents(changed: set[str], edges: list[imports.Edge]) -> set[str]:
    """Every file that imports a changed file, transitively (the changed files included)."""
    importers: dict[str, set[str]] = defaultdict(set)
    for edge in edges:
        importers[edge.target].add(edge.source)
    seen = set(changed)
    stack = list(changed)
    while stack:
        for source in importers.get(stack.pop(), ()):
            if source not in seen:
                seen.add(source)
                stack.append(source)
    return seen


def select(root: Path, changed: list[str], *, depth: str) -> Selection:
    """The tests `changed` could break, at `depth` "changed" or "affected" (module docstring)."""
    result = Selection()
    files = testscan.scan(root)
    tests = {f.path for f in files}
    for suite, wide in SUITE_WIDE.items():
        hits = [c for c in changed if c in wide]
        if hits:
            result.whole.add(suite)
            result.reasons.append(f"{suite}: every test, because {', '.join(hits)} changed")
    chosen: set[str] = set()
    for path in changed:
        if path in tests:
            chosen.add(path)
        chosen |= _beside(path, tests)
    if depth == "affected":
        edges = imports.scan(root) + _cli_edges(root)
        chosen |= _dependents(set(changed), edges) & tests
    non_code = [c for c in changed if not c.endswith(CODE_SUFFIXES) and c not in sum(SUITE_WIDE.values(), ())]
    if non_code:
        readers = {f.path for f in files for t in f.tests if t.tags & REPO_READING_KINDS}
        chosen |= readers
        shown = ", ".join(non_code[:3]) + (" ..." if len(non_code) > 3 else "")
        result.reasons.append(f"policy, sync and snapshot tests, because files that are not code changed ({shown})")
    for path in chosen:
        suite = testscan.suite_of(path)
        if suite not in result.whole:
            result.files[suite].add(path)
    return result
