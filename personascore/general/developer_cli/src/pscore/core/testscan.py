"""Reading tests' tags from source, without running them: the "tests: tagged" lint and `pscore analyze tests`.

Every test carries tags from test-tags.toml (CONTRIBUTING.md). In Python they are pytest marks: a
module-level `pytestmark = [pytest.mark.unit, pytest.mark.record_store]`, plus decorators on a test or a `Test*` class.
pytest merges them, so a test's tags are the union of all three. In TypeScript they are Vitest's file-level
`// @module-tag unit` comments (one tag per comment) plus a test's own `{ tags: [...] }` option.

The scan reads source with the `ast` module (Python) and Vitest's own comment pattern (TypeScript), so it sees
what the runners see. What it cannot see statically, such as a module fixture that wraps `fresh_store`, the
pytest collection hook in the conftests checks at run time.

Findings fail `pscore lint`'s plain "tests: tagged" gate: every test was tagged when the rule came in, so there is
no baseline. `pscore analyze tests` lists the same findings.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from pscore.core.ratchet import Finding
from pscore.core.testtags import Registry

CHECK = "test-tags"
APP = "personascore"
CLI_PREFIX = "personascore/general/developer_cli/"
SKIP_DIRS = frozenset({"node_modules", ".venv", "__pycache__", "dist", "dist-mock", "command_golden"})
TEST_FILE = re.compile(r"_test\.(py|ts|tsx)$")
# pytest's own marks and plugins' marks: not tags, so neither counted nor reported as unknown.
BUILTIN_MARKS = frozenset(
    {"parametrize", "asyncio", "skip", "skipif", "xfail", "usefixtures", "filterwarnings", "timeout", "anyio"}
)
# Vitest's own pattern (vitest/dist, detectCodeBlock): a `//` or `*` comment, `@module-tag`, one name.
MODULE_TAG = re.compile(r"(?://|\*)\s*@module-tag\s+([\w\-/]+)\b")
JSDOM = re.compile(r"@vitest-environment\s+jsdom\b")
# One test call and its options object, if it has one: it("title", { tags: ["slow"] }, fn). `.each(...)` tables
# are allowed between the name and the call. The title may be any string literal; the options are found by
# looking for the `tags:` key right after it.
TS_TEST = re.compile(
    r"""\b(?:it|test)(?:\.each\([\s\S]*?\))?\(\s*(?P<q>["'`])(?P<title>(?:\\.|(?!(?P=q)).)*)(?P=q)\s*,"""
    r"""(?:\s*\{[^{}]*?\btags:\s*\[(?P<tags>[^\]]*)\])?""",
)
TS_TAG_NAME = re.compile(r"""["'`]([^"'`]+)["'`]""")
# Fixtures (by parameter name) that mean a test uses a real MongoDB or starts processes. The conftest hook
# checks the full fixture closure at run time; this catches the direct uses early, in `pscore lint`.
RECORD_STORE_FIXTURES = frozenset({"store", "deal", "northwind", "analysed"})
SUBPROCESS_NAMES = frozenset({"repo", "make_repo", "run_cli", "git", "subprocess"})


class Suite(StrEnum):
    """Which test runner a file belongs to."""

    backend = "backend"
    frontend = "frontend"
    cli = "cli"


@dataclass(frozen=True)
class TestCase:
    """One test as written: name, line and the tags it carries (its file's and its own)."""

    name: str
    line: int
    tags: frozenset[str]
    # Names the test's signature and body mention, for the needs checks (Python only).
    uses: frozenset[str] = frozenset()


@dataclass
class TestFile:
    """One test file: where it is, which runner runs it and its tests."""

    path: str  # repository-relative, posix
    suite: Suite
    module: str | None  # the app module (analysis, documents, ...); None for the CLI
    file_tags: frozenset[str]
    tests: list[TestCase] = field(default_factory=list[TestCase])
    jsdom: bool = False


def suite_of(rel: str) -> Suite:
    """Which runner runs a repository-relative test file."""
    if rel.startswith(CLI_PREFIX):
        return Suite.cli
    return Suite.backend if rel.endswith(".py") else Suite.frontend


def module_of(rel: str) -> str | None:
    """The app module of a repository-relative path (`personascore/<module>/...`), or None for the CLI."""
    parts = rel.split("/")
    if rel.startswith(CLI_PREFIX) or len(parts) < 3 or parts[0] != APP:
        return None
    return parts[1]


def test_files(root: Path) -> Iterator[Path]:
    """Every `*_test.py|ts|tsx` under root/personascore, the CLI's included, sorted."""
    stack = [root / APP]
    found: list[Path] = []
    while stack:
        folder = stack.pop()
        for entry in folder.iterdir():
            if entry.is_dir():
                if entry.name not in SKIP_DIRS:
                    stack.append(entry)
            elif TEST_FILE.search(entry.name):
                found.append(entry)
    yield from sorted(found)


def scan(root: Path) -> list[TestFile]:
    """Read the tags of every test file in the repository."""
    out: list[TestFile] = []
    for path in test_files(root):
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        out.append(scan_python(rel, text) if path.suffix == ".py" else scan_ts(rel, text))
    return out


# ---- Python ----


def _mark_name(node: ast.expr) -> str | None:
    """`pytest.mark.x`, `pytest.mark.x(...)` or `mark.x` -> "x"; anything else -> None."""
    if isinstance(node, ast.Call):
        node = node.func
    if not isinstance(node, ast.Attribute):
        return None
    owner = node.value
    if isinstance(owner, ast.Attribute) and owner.attr == "mark" and isinstance(owner.value, ast.Name):
        return node.attr
    if isinstance(owner, ast.Name) and owner.id == "mark":
        return node.attr
    return None


def _marks(node: ast.expr) -> set[str]:
    """The tags in a `pytestmark` value: one mark, or a list or tuple of them."""
    items = node.elts if isinstance(node, ast.List | ast.Tuple) else [node]
    names = {_mark_name(item) for item in items}
    return {n for n in names if n and n not in BUILTIN_MARKS}


def _pytestmark(body: list[ast.stmt]) -> set[str]:
    """The tags a module or class body assigns to `pytestmark`."""
    tags: set[str] = set()
    for stmt in body:
        if isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in stmt.targets):
            tags |= _marks(stmt.value)
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.target.id == "pytestmark":
            tags |= _marks(stmt.value) if stmt.value else set()
    return tags


def _decorator_tags(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> set[str]:
    """The tags a test function or class is decorated with."""
    names = {_mark_name(d) for d in node.decorator_list}
    return {n for n in names if n and n not in BUILTIN_MARKS}


def _uses(node: ast.FunctionDef | ast.AsyncFunctionDef) -> frozenset[str]:
    """The fixtures a test takes and the functions it calls by name (`run_cli(...)`, `subprocess.run(...)`).

    Calls rather than every name, so a local variable that happens to be called `repo` is not mistaken for the
    fixture; `subprocess.<anything>(...)` is recorded as "subprocess".
    """
    params = {a.arg for a in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]}
    calls: set[str] = set()
    for call in ast.walk(node):
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        if isinstance(func, ast.Name):
            calls.add(func.id)
        elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "subprocess":
            calls.add("subprocess")
    return frozenset(params | calls)


def scan_python(rel: str, text: str) -> TestFile:
    """Read one Python test file: `pytestmark`, class and function marks, and every `test_*`."""
    tree = ast.parse(text, filename=rel)
    file_tags = _pytestmark(tree.body)
    tests: list[TestCase] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test"):
            tests.append(TestCase(node.name, node.lineno, frozenset(file_tags | _decorator_tags(node)), _uses(node)))
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            # pytest collects methods of Test* classes; class marks and the class's own pytestmark apply to them.
            class_tags = file_tags | _decorator_tags(node) | _pytestmark(node.body)
            for item in node.body:
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef) and item.name.startswith("test"):
                    tags = frozenset(class_tags | _decorator_tags(item))
                    tests.append(TestCase(f"{node.name}::{item.name}", item.lineno, tags, _uses(item)))
    return TestFile(rel, suite_of(rel), module_of(rel), frozenset(file_tags), tests)


# ---- TypeScript ----


def scan_ts(rel: str, text: str) -> TestFile:
    """Read one Vitest file: its `@module-tag` comments, its jsdom header and every `it`/`test` call's tags."""
    file_tags = frozenset(MODULE_TAG.findall(text))
    tests: list[TestCase] = []
    for match in TS_TEST.finditer(text):
        own = frozenset(TS_TAG_NAME.findall(match.group("tags") or ""))
        line = text.count("\n", 0, match.start()) + 1
        tests.append(TestCase(match.group("title"), line, file_tags | own))
    return TestFile(rel, suite_of(rel), module_of(rel), file_tags, tests, jsdom=bool(JSDOM.search(text)))


# ---- the rules ----


def problems(file: TestFile, registry: Registry) -> list[Finding]:
    """Everything wrong with one file's tags, one finding per problem (CONTRIBUTING.md, "Rules")."""
    out: list[Finding] = []

    def add(line: int, rule: str, message: str) -> None:
        out.append(Finding(CHECK, file.path, line, rule, message))

    for tag in sorted(file.file_tags - set(registry.tags)):
        add(1, "unknown-tag", f"file tag {tag!r} is not in test-tags.toml")
    if file.suite is Suite.frontend:
        # A Vitest file is one level: the level goes in its header, and a file with tests at two levels is split
        # into `<name>_<aspect>_test.tsx` files (AGENTS.md).
        levels = file.file_tags & registry.in_dimension("level")
        if len(levels) != 1:
            got = ", ".join(sorted(levels)) or "none"
            add(1, "level", f"needs exactly one level as `// @module-tag <level>` in its header (has {got})")
        if file.jsdom != ("dom" in file.file_tags):
            want = "carries `// @module-tag dom`" if file.jsdom else "does not run in jsdom, so drop the dom tag"
            add(1, "dom", f"jsdom header and dom tag disagree: a jsdom file {want}")
    for test in file.tests:
        out += _test_problems(file, test, registry)
    return out


def _test_problems(file: TestFile, test: TestCase, registry: Registry) -> list[Finding]:
    """The problems of one test: unknown tags, dimension counts and needs it evidently has but does not declare."""
    out: list[Finding] = []
    where = f"{test.name}:"

    def add(rule: str, message: str) -> None:
        out.append(Finding(CHECK, file.path, test.line, rule, f"{where} {message}"))

    for tag in sorted(test.tags - file.file_tags - set(registry.tags)):
        add("unknown-tag", f"tag {tag!r} is not in test-tags.toml")
    for dimension, rule in sorted(registry.dimensions.items()):
        have = sorted(test.tags & registry.in_dimension(dimension))
        # A Vitest file's level is checked once for the whole file above, not again for each test.
        if dimension == "level" and file.suite is Suite.frontend:
            continue
        if rule == "exactly-one" and len(have) != 1:
            choices = ", ".join(sorted(registry.in_dimension(dimension)))
            add(dimension, f"needs exactly one {dimension} tag ({choices}); has {', '.join(have) or 'none'}")
        elif rule == "at-most-one" and len(have) > 1:
            add(dimension, f"has more than one {dimension} tag: {', '.join(have)}")
    if file.suite is not Suite.frontend:
        if "record_store" in registry.tags and test.uses & RECORD_STORE_FIXTURES and "record_store" not in test.tags:
            add("needs", f"uses {', '.join(sorted(test.uses & RECORD_STORE_FIXTURES))}, so it needs the record_store tag")
        if file.suite is Suite.cli and test.uses & SUBPROCESS_NAMES and "subprocess" not in test.tags:
            add("needs", f"uses {', '.join(sorted(test.uses & SUBPROCESS_NAMES))}, so it needs the subprocess tag")
    return out


def findings(root: Path, registry: Registry) -> list[Finding]:
    """Every tagging problem in the repository's tests."""
    return [f for file in scan(root) for f in problems(file, registry)]
