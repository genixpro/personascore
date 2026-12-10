"""The app's import graph, in Python and TypeScript, at file and at module level.

The app is laid out domain first (AGENTS.md): `personascore/<module>/<layer>/...`, where the
module is `general`, `ontology`, `deals`, `documents`, `analysis` or `sample_deal`, and the layer is
`backend` or `frontend`. A *unit* is one module's layer, such as `documents/backend`; the architecture
rules (`boundaries.py`) are written between units, and `pscore analyze graph` draws them.

Python imports are absolute (`from personascore.analysis.backend.checks import ...`; ruff bans relative
ones). TypeScript imports use `@/` for `personascore/` or are relative to the importing file; bare package
imports (`react`) are outside the app and ignored. Type-only imports count: they still couple the code.
Tests and test helpers are included, marked, so rules can treat them apart. The developer CLI is its own
project and is not part of the graph.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

APP = "personascore"
# developer_cli is skipped because pscore is its own project (module docstring); the rest are dependencies and
# build output.
SKIP_DIRS = frozenset({"node_modules", ".venv", "__pycache__", "dist", "dist-mock", "developer_cli"})
PY_SUFFIXES = (".py",)
TS_SUFFIXES = (".ts", ".tsx")
# How an extensionless specifier resolves: the file with a TypeScript extension, else a folder's index file.
TS_RESOLVE = (".ts", ".tsx", "/index.ts", "/index.tsx")
# import ... from "x";  export ... from "x";  import "x";  import("x");  vi.mock("x")
# A regex, not a parser: it recognises the five forms listed above, which is how the app imports. `[^;]*?`
# lets a multi-line `import { a, b } from "x"` match, and vi.mock counts because mocking a module couples to it.
TS_IMPORT = re.compile(
    r"""(?:^|[\s;])(?:import|export)\s[^;]*?\bfrom\s*["']([^"']+)["']"""
    r"""|(?:^|[\s;])import\s*["']([^"']+)["']"""
    r"""|\bimport\(\s*["']([^"']+)["']\s*\)"""
    r"""|\bvi\.mock\(\s*["']([^"']+)["']""",
    re.MULTILINE,
)
# The test naming rules of AGENTS.md: `_test` files, `_testing` helpers and conftest.py.
TEST_NAME = re.compile(r"(_test|_testing)\.(py|ts|tsx)$|^conftest\.py$")


@dataclass(frozen=True)
class Edge:
    """One import: the importing file, the imported file (repository-relative) and the line."""

    source: str
    target: str
    line: int

    @property
    def test(self) -> bool:
        """Whether the importing file is a test or a test helper."""
        return bool(TEST_NAME.search(PurePosixPath(self.source).name))


def unit(path: str) -> str | None:
    """The `<module>/<layer>` a repository-relative app path belongs to, or None outside one."""
    parts = PurePosixPath(path).parts
    # Only paths under a module's backend/ or frontend/ belong to a unit; a module's other layers (such as
    # developer_cli) do not.
    if len(parts) >= 3 and parts[0] == APP and parts[2] in {"backend", "frontend"}:
        return f"{parts[1]}/{parts[2]}"
    return None


def _files(root: Path) -> list[Path]:
    """Every Python and TypeScript file under `root`/personascore, skipping SKIP_DIRS, in a stable sorted order."""
    found: list[Path] = []
    stack = [root / APP]
    while stack:
        folder = stack.pop()
        for entry in sorted(folder.iterdir()):
            if entry.is_dir():
                if entry.name not in SKIP_DIRS:
                    stack.append(entry)
            elif entry.suffix in PY_SUFFIXES + TS_SUFFIXES:
                found.append(entry)
    return found


def _python_target(module: str, known: set[str]) -> str | None:
    """The file a dotted `personascore...` module name refers to, trying shorter prefixes for `from x import name`."""
    parts = module.split(".")
    # `from personascore.a.b import c` may name a module (a/b/c.py) or an attribute of a/b.py: try the longest dotted
    # prefix first and drop one part at a time until a known file matches.
    while parts and parts[0] == APP:
        base = "/".join(parts)
        for candidate in (f"{base}.py", f"{base}/__init__.py"):
            if candidate in known:
                return candidate
        parts = parts[:-1]
    return None


def python_imports(source: str, rel: str, known: set[str]) -> list[Edge]:
    """The app files one Python file imports."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        # A file that does not parse cannot be analysed; ruff and the type checker report the syntax error.
        return []
    edges: list[Edge] = []
    # ast.walk also finds imports inside functions (deferred imports), which couple code just as much.
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import | ast.ImportFrom):
            continue
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        # Relative imports (level > 0) are banned by ruff, so only absolute `from` imports need resolving.
        elif node.module and node.level == 0:
            names = [f"{node.module}.{a.name}" for a in node.names]
        for name in names:
            if name.split(".")[0] != APP:
                continue
            target = _python_target(name, known)
            # A file importing itself (a package's __init__ resolving to itself) is not an edge.
            if target and target != rel:
                edges.append(Edge(rel, target, node.lineno))
    return edges


def _ts_target(spec: str, rel: str, known: set[str]) -> str | None:
    """The app file a TypeScript import specifier refers to, or None for a package or an unresolvable path."""
    if spec.startswith("@/"):
        base = f"{APP}/{spec[2:]}"
    elif spec.startswith("."):
        joined = PurePosixPath(rel).parent / spec
        normal: list[str] = []
        # Normalise `..` and `.` by hand: PurePosixPath keeps them, and os.path would consult the real filesystem.
        for part in joined.parts:
            if part == "..":
                if normal:
                    normal.pop()
            elif part != ".":
                normal.append(part)
        base = "/".join(normal)
    else:
        return None
    # The specifier may already name the file with its extension.
    if base in known:
        return base
    return next((base + ending for ending in TS_RESOLVE if base + ending in known), None)


def ts_imports(source: str, rel: str, known: set[str]) -> list[Edge]:
    """The app files one TypeScript file imports."""
    edges: list[Edge] = []
    for match in TS_IMPORT.finditer(source):
        group = match.lastindex or 1  # exactly one alternative matched, and it is the last group that did
        target = _ts_target(match.group(group), rel, known)
        if target and target != rel:
            # The line number is the count of newlines before the specifier, plus one.
            edges.append(Edge(rel, target, source.count("\n", 0, match.start(group)) + 1))
    return edges


def scan(root: Path) -> list[Edge]:
    """Every import between app files under `root`/personascore."""
    files = _files(root)
    known = {f.relative_to(root).as_posix() for f in files}
    edges: list[Edge] = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        edges += python_imports(text, rel, known) if path.suffix in PY_SUFFIXES else ts_imports(text, rel, known)
    return edges


def unit_graph(edges: list[Edge], *, tests: bool = False) -> Counter[tuple[str, str]]:
    """Imports between different units, counted: (from unit, to unit) -> number of imports."""
    graph: Counter[tuple[str, str]] = Counter()
    for edge in edges:
        if edge.test and not tests:
            continue
        a, b = unit(edge.source), unit(edge.target)
        # Imports within one unit are its own business; only imports between units make the architecture graph.
        if a and b and a != b:
            graph[a, b] += 1
    return graph


def cycles(graph: Counter[tuple[str, str]] | set[tuple[str, str]]) -> list[list[str]]:
    """The strongly connected groups of more than one node (Tarjan), each sorted, largest first."""
    # Sorted nodes make the traversal, and so the output, deterministic.
    nodes = sorted({n for pair in graph for n in pair})
    out_edges: dict[str, list[str]] = {n: [] for n in nodes}
    for a, b in graph:
        out_edges[a].append(b)
    # Tarjan's algorithm: index is the visit order, low the smallest index reachable from a node's subtree; a node
    # whose low equals its own index is the root of a strongly connected group.
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    groups: list[list[str]] = []
    counter = 0

    def visit(node: str) -> None:
        nonlocal counter
        index[node] = low[node] = counter
        counter += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in out_edges[node]:
            if nxt not in index:
                # Recursive: the depth grows with the longest import chain, so a chain nearing Python's recursion
                # limit (1000) would need an iterative version.
                visit(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in on_stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            group: list[str] = []
            while True:
                top = stack.pop()
                on_stack.discard(top)
                group.append(top)
                if top == node:
                    break
            # Single nodes are trivially "strongly connected"; only groups of two or more are cycles.
            if len(group) > 1:
                groups.append(sorted(group))

    for node in nodes:
        if node not in index:
            visit(node)
    # Largest groups first: they are the most tangled and the most worth breaking up.
    return sorted(groups, key=lambda g: (-len(g), g))
