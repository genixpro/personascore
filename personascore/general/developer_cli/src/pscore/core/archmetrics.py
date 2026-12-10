"""Architecture metrics: measures of the classic design principles, computed from the app's own source.

Each measure here stands for one or more principles:

- package coupling and stability (Robert C. Martin): afferent coupling Ca, efferent coupling Ce,
  instability I = Ce / (Ca + Ce), abstractness A, and distance from the main sequence D = |A + I - 1|,
  per unit (`<module>/<layer>`);
- the Stable Dependencies Principle: a unit should depend only on units at least as stable as itself;
- propagation cost (MacCormack et al.): the share of files a change to an average file can reach
  through imports; a measure of how tangled the whole is;
- hub files: the highest fan-in times fan-out, where a change ripples furthest;
- encapsulation: imports of another file's private (`_name`) definitions;
- the Law of Demeter: long attribute chains such as `a.b.c.d`, which reach through other objects;
- class cohesion (LCOM4) for the Single Responsibility Principle: a class whose methods fall into groups
  that share no attributes is really several classes;
- the Interface Segregation Principle: protocols and interfaces with many members;
- module size ("god modules"): files with very many lines or top-level definitions;
- change coupling (logical coupling, Gall et al.): files in different units that keep changing in the
  same commits, a dependency no import shows.

Acyclic dependencies, layering, complexity and duplication are measured elsewhere (`boundaries.py`,
`analyzers.py`). These measures are reports, not gates: each has thresholds a reader can argue with,
and they guide refactoring rather than block pushes.
"""

from __future__ import annotations

import ast
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path, PurePosixPath

from pscore.core import imports

DEMETER_DEPTH = 4
LCOM_MIN_METHODS = 4
WIDE_INTERFACE = 8
BIG_FILE_LINES = 600
BIG_FILE_DEFS = 30
SDP_MARGIN = 0.1
# Change-coupling thresholds are code-maat's defaults (Tornhill): changesets of at most 30 files, at least 5
# revisions of each file, at least 5 shared revisions, and a degree of coupling of at least 30%.
CO_CHANGE_MIN = 5
MIN_REVISIONS = 5
MAX_CHANGESET = 30
MIN_COUPLING = 0.3
TS_ABSTRACT = re.compile(r"^export\s+(?:declare\s+)?(?:interface|type)\s+\w+", re.MULTILINE)
TS_CONCRETE = re.compile(r"^export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let|enum)\s+\w*", re.MULTILINE)
TS_INTERFACE = re.compile(r"^export\s+interface\s+(\w+)[^{]*\{(.*?)^\}", re.MULTILINE | re.DOTALL)
ABSTRACT_BASES = frozenset({"Protocol", "ABC", "ABCMeta"})


@dataclass(frozen=True)
class UnitMetrics:
    """Coupling and stability of one unit."""

    unit: str
    ca: int
    ce: int
    abstract: int
    concrete: int

    @property
    def instability(self) -> float:
        """Ce / (Ca + Ce): 0 is maximally stable (only depended on), 1 maximally unstable (only depends)."""
        total = self.ca + self.ce
        return self.ce / total if total else 0.0

    @property
    def abstractness(self) -> float:
        """Share of the unit's exported definitions that are abstract (protocols, ABCs, interfaces, types)."""
        total = self.abstract + self.concrete
        return self.abstract / total if total else 0.0

    @property
    def distance(self) -> float:
        """|A + I - 1|: 0 on the main sequence; near 1 is the zone of pain (stable, concrete) or uselessness."""
        return abs(self.abstractness + self.instability - 1)


@dataclass
class Source:
    """The app's files, parsed once for every measure."""

    root: Path
    edges: list[imports.Edge]
    python: dict[str, ast.Module] = field(default_factory=dict[str, ast.Module])
    typescript: dict[str, str] = field(default_factory=dict[str, str])
    lines: dict[str, int] = field(default_factory=dict[str, int])


def _is_test(path: str) -> bool:
    return bool(imports.TEST_NAME.search(PurePosixPath(path).name))


def load(root: Path) -> Source:
    """Parse every non-test app file under `root`/personascore, and its import graph."""
    source = Source(root, [e for e in imports.scan(root) if not e.test])
    for path in sorted((root / imports.APP).rglob("*")):
        rel = path.relative_to(root).as_posix()
        if not path.is_file() or _is_test(rel) or any(p in imports.SKIP_DIRS for p in path.parts):
            continue
        if path.suffix in imports.PY_SUFFIXES:
            text = path.read_text(encoding="utf-8")
            try:
                source.python[rel] = ast.parse(text)
            except SyntaxError:
                continue
        elif path.suffix in imports.TS_SUFFIXES and not rel.endswith((".gen.ts", ".d.ts")):
            text = path.read_text(encoding="utf-8")
            source.typescript[rel] = text
        else:
            continue
        source.lines[rel] = text.count("\n") + 1
    return source


# ---------------------------------------------------------------- package coupling and stability


def _python_abstract(tree: ast.Module) -> tuple[int, int]:
    """(abstract, concrete) public top-level classes and functions in one Python module."""
    abstract = concrete = 0
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            bases = {b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else "" for b in node.bases}
            has_abstract_method = any(
                isinstance(d, ast.Name | ast.Attribute) and (d.id if isinstance(d, ast.Name) else d.attr) == "abstractmethod"
                for item in node.body
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef)
                for d in item.decorator_list
            )
            if bases & ABSTRACT_BASES or has_abstract_method:
                abstract += 1
            else:
                concrete += 1
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and not node.name.startswith("_"):
            concrete += 1
    return abstract, concrete


def unit_metrics(source: Source) -> list[UnitMetrics]:
    """Ca, Ce, abstractness and distance for every unit, from imports between different units."""
    afferent: dict[str, set[str]] = defaultdict(set)
    efferent: dict[str, set[str]] = defaultdict(set)
    for edge in source.edges:
        a, b = imports.unit(edge.source), imports.unit(edge.target)
        if a and b and a != b:
            # Martin counts classes; files are this codebase's natural unit of import.
            efferent[a].add(edge.target)
            afferent[b].add(edge.source)
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for rel, tree in source.python.items():
        unit = imports.unit(rel)
        if unit:
            a, c = _python_abstract(tree)
            counts[unit][0] += a
            counts[unit][1] += c
    for rel, text in source.typescript.items():
        unit = imports.unit(rel)
        if unit:
            counts[unit][0] += len(TS_ABSTRACT.findall(text))
            counts[unit][1] += len(TS_CONCRETE.findall(text))
    units = sorted(set(counts) | set(afferent) | set(efferent))
    return [UnitMetrics(u, len(afferent[u]), len(efferent[u]), counts[u][0], counts[u][1]) for u in units]


def sdp_violations(source: Source, metrics: list[UnitMetrics]) -> list[tuple[str, str, float, float]]:
    """Unit dependencies that point at a less stable unit: (from, to, I(from), I(to))."""
    by_unit = {m.unit: m.instability for m in metrics}
    pairs = imports.unit_graph(source.edges)
    return sorted(
        (a, b, by_unit[a], by_unit[b])
        for (a, b) in pairs
        if a in by_unit and b in by_unit and by_unit[b] > by_unit[a] + SDP_MARGIN
    )


# ---------------------------------------------------------------- whole-graph measures


def propagation_cost(source: Source) -> float:
    """Average share of app files reachable from a file through imports (its own included), in percent."""
    graph: dict[str, set[str]] = defaultdict(set)
    nodes = set(source.python) | set(source.typescript)
    for edge in source.edges:
        if edge.source in nodes and edge.target in nodes:
            graph[edge.source].add(edge.target)
    if not nodes:
        return 0.0
    total = 0
    for start in nodes:
        seen = {start}
        stack = [start]
        while stack:
            for nxt in graph[stack.pop()]:
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        total += len(seen)
    return 100.0 * total / (len(nodes) ** 2)


def hubs(source: Source, top: int) -> list[tuple[str, int, int]]:
    """Files with the most fan-in times fan-out: (path, fan-in, fan-out)."""
    fan_in: Counter[str] = Counter()
    fan_out: Counter[str] = Counter()
    for edge in {(e.source, e.target) for e in source.edges}:
        fan_out[edge[0]] += 1
        fan_in[edge[1]] += 1
    ranked = sorted(set(fan_in) | set(fan_out), key=lambda p: (-(fan_in[p] * fan_out[p]), p))
    return [(p, fan_in[p], fan_out[p]) for p in ranked[:top] if fan_in[p] * fan_out[p] > 0]


# ---------------------------------------------------------------- file- and class-level measures


def private_imports(source: Source) -> list[tuple[str, int, str]]:
    """Imports of another module's private names: (importing file, line, what)."""
    found: list[tuple[str, int, str]] = []
    for rel, tree in source.python.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(imports.APP):
                found += [
                    (rel, node.lineno, f"{node.module}.{a.name}")
                    for a in node.names
                    if a.name.startswith("_") and not a.name.startswith("__")
                ]
    return found


def _chain_depth(node: ast.Attribute) -> tuple[int, str]:
    depth, current = 0, node
    while isinstance(current, ast.Attribute):
        depth += 1
        current = current.value
    head = current.id if isinstance(current, ast.Name) else ""
    return depth, head


def demeter(source: Source) -> list[tuple[str, int, str]]:
    """Attribute chains of DEMETER_DEPTH or more links (`a.b.c.d`), outermost only: (file, line, chain)."""
    found: list[tuple[str, int, str]] = []
    for rel, tree in source.python.items():
        inner: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and id(node) not in inner:
                current = node.value
                while isinstance(current, ast.Attribute):
                    inner.add(id(current))
                    current = current.value
                depth, head = _chain_depth(node)
                # Module paths (`os.path.x`) and enum members read as chains but reach through nothing.
                if depth >= DEMETER_DEPTH and head not in {"os", "self.__class__"}:
                    found.append((rel, node.lineno, ast.unparse(node)))
    return found


def _is_interface(node: ast.ClassDef) -> bool:
    bases = {b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else "" for b in node.bases}
    return bool(bases & ABSTRACT_BASES)


def lcom4(cls: ast.ClassDef) -> tuple[int, int]:
    """(LCOM4, method count): connected groups of instance methods, linked by a shared `self` attribute or a call.

    Hitz & Montazeri (1995). Dunder methods, static and class methods, and methods touching no instance state
    are not counted; a method that uses `self` as a whole counts as touching every attribute.
    """
    methods = {
        n.name: n
        for n in cls.body
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and not (n.name.startswith("__") and n.name.endswith("__"))
    }
    uses: dict[str, set[str]] = {}
    whole: set[str] = set()
    for name, fn in methods.items():
        touched: set[str] = set()
        as_base: set[int] = set()
        for node in ast.walk(fn):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in {"self", "cls"}:
                touched.add(node.attr)
                as_base.add(id(node.value))
        # `self` used whole (passed to `dataclasses.replace`, returned, compared) touches every attribute at once.
        # Without this, value objects whose methods copy themselves look like unrelated groups.
        if any(isinstance(n, ast.Name) and n.id == "self" and id(n) not in as_base for n in ast.walk(fn)):
            whole.add(name)
        uses[name] = touched
    everything = set().union(*uses.values()) if uses else set()
    for name in whole:
        uses[name] = uses[name] | everything | {"<self>"}
    # Following common LCOM4 practice, static and class methods (constructors, helpers) and methods that use no
    # instance state at all are left out: they belong to no group, so counting each as one inflates the score.
    for name, fn in list(methods.items()):
        decorators = {d.id for d in fn.decorator_list if isinstance(d, ast.Name)}
        if decorators & {"staticmethod", "classmethod"} or not uses[name]:
            del methods[name]
            del uses[name]
    parent = {m: m for m in methods}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in combinations(methods, 2):
        if uses[a] & uses[b] or b in uses[a] or a in uses[b]:
            parent[find(a)] = find(b)
    return len({find(m) for m in methods}), len(methods)


def incohesive_classes(source: Source) -> list[tuple[str, int, str, int, int]]:
    """Classes whose methods split into unrelated groups: (file, line, class, LCOM4, methods)."""
    found: list[tuple[str, int, str, int, int]] = []
    for rel, tree in source.python.items():
        for node in ast.walk(tree):
            # Protocols and abstract bases are interfaces: their methods share no state by design.
            if isinstance(node, ast.ClassDef) and not _is_interface(node):
                groups, count = lcom4(node)
                if count >= LCOM_MIN_METHODS and groups > 1:
                    found.append((rel, node.lineno, node.name, groups, count))
    return sorted(found, key=lambda f: (-f[3], f[0]))


def wide_interfaces(source: Source) -> list[tuple[str, int, str, int]]:
    """Protocols, ABCs and TypeScript interfaces with WIDE_INTERFACE or more members: (file, line, name, members)."""
    found: list[tuple[str, int, str, int]] = []
    for rel, tree in source.python.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                bases = {b.id if isinstance(b, ast.Name) else "" for b in node.bases}
                if bases & ABSTRACT_BASES:
                    members = sum(isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.AnnAssign) for n in node.body)
                    if members >= WIDE_INTERFACE:
                        found.append((rel, node.lineno, node.name, members))
    for rel, text in source.typescript.items():
        for match in TS_INTERFACE.finditer(text):
            members = sum(1 for line in match.group(2).splitlines() if re.match(r"\s+(readonly\s+)?\w+\??\s*[:(]", line))
            if members >= WIDE_INTERFACE:
                found.append((rel, text.count("\n", 0, match.start()) + 1, match.group(1), members))
    return sorted(found, key=lambda f: -f[3])


def big_files(source: Source) -> list[tuple[str, int, int]]:
    """Files over BIG_FILE_LINES lines or BIG_FILE_DEFS top-level definitions: (file, lines, definitions)."""
    found: list[tuple[str, int, int]] = []
    for rel, count in source.lines.items():
        if rel in source.python:
            defs = sum(isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) for n in source.python[rel].body)
        else:
            defs = len(TS_CONCRETE.findall(source.typescript[rel])) + len(TS_ABSTRACT.findall(source.typescript[rel]))
        if count >= BIG_FILE_LINES or defs >= BIG_FILE_DEFS:
            found.append((rel, count, defs))
    return sorted(found, key=lambda f: -f[1])


def change_coupling(commits: list[list[str]], top: int) -> list[tuple[str, str, int, float]]:
    """File pairs in different units that change together: (a, b, shared commits, degree of coupling).

    `commits` lists the app files each commit touched. Very large commits (over 30 files: reformats, moves)
    are skipped, because they couple everything with everything. Thresholds and the degree follow code-maat.
    """
    together: Counter[tuple[str, str]] = Counter()
    alone: Counter[str] = Counter()
    for files in commits:
        app = sorted({f for f in files if imports.unit(f) and not _is_test(f) and ".gen." not in f})
        if len(app) > MAX_CHANGESET:
            continue
        alone.update(app)
        for a, b in combinations(app, 2):
            if imports.unit(a) != imports.unit(b):
                together[a, b] += 1
    # code-maat's degree of coupling: shared revisions over the average revisions of the two files.
    ranked: list[tuple[str, str, int, float]] = []
    for (a, b), n in together.items():
        degree = n / ((alone[a] + alone[b]) / 2)
        if n >= CO_CHANGE_MIN and min(alone[a], alone[b]) >= MIN_REVISIONS and degree >= MIN_COUPLING:
            ranked.append((a, b, n, degree))
    return sorted(ranked, key=lambda r: (-r[3], -r[2]))[:top]


def parse_git_log(text: str) -> list[list[str]]:
    """`git log --name-only --format=format:@@` output as one file list per commit."""
    commits: list[list[str]] = []
    for block in text.split("@@"):
        files = [line.strip() for line in block.splitlines() if line.strip()]
        if files:
            commits.append(files)
    return commits
