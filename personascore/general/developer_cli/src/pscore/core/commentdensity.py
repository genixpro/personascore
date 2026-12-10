"""The comment-density rule: no long stretch of logic without a comment saying why.

CONTRIBUTING.md (section 5, "Comment frequently inside function bodies") sets the standard that a
reader should rarely meet more than a handful of lines of non-trivial logic without a comment explaining the
reasoning. This turns that into a measurable floor: a stretch of more than MAX_GAP statements in a row with no
comment among them is one finding. It is deliberately a floor, not a quality judge: it cannot tell a useful comment
from a useless one, which is the reviewer's job, but it stops whole functions landing with none.

What counts is statements, not physical lines, so a model built field by field or a long argument list counts
once, and the rule never asks for a comment per field (practices.md rules out comments that restate code):
- Python: each statement inside a function body counts once, on its first line (module-level constants and data
  tables are not logic). Comments, trailing comments and docstrings (a nested function's included) break a stretch.
- TypeScript/TSX: a line counts when it ends a statement (`;`) or opens a block (`{`); object fields, parameters,
  JSX and imports do not. `//`, `/* */` (also over several lines), JSDoc and JSX `{/* */}` comments break a
  stretch, including at the end of a code line.

Tests (held to docstrings that name their invariant) and generated files are not scanned. Findings go through the
ratchet (`ratchet.py`) as check `comment-density`, so existing stretches are recorded and new ones are refused.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

from pscore.core.ratchet import Finding

CHECK = "comment-density"
# The longest run of code lines allowed without a comment. "A handful" in practices.md; ten leaves room for a
# straightforward block (a short JSX tree, a model built field by field) without asking for filler comments.
MAX_GAP = 10
SKIP_DIRS = frozenset({"node_modules", ".venv", "__pycache__", "dist", "developer_cli"})
# A line that is only closing brackets and punctuation, such as `)`, `});` or `]`: nothing to explain.
_CLOSER = re.compile(r"^[\s)\]}>;,]*$")
# A `//` comment starts at the beginning of a line or after whitespace or a delimiter; `https://` inside a string has
# a colon before it and is not one.
_LINE_COMMENT = re.compile(r"(^|[\s;,{}()\[\]])//")


def _is_test_or_generated(path: Path) -> bool:
    """Tests, test helpers and generated files, which this rule does not measure."""
    name = path.name
    return "_test." in name or "_testing." in name or ".gen." in name or name.endswith(".d.ts")


def _app_files(root: Path) -> list[Path]:
    """The app's Python and TypeScript sources under `root`/personascore, in a stable order."""
    files = [
        p
        for p in (root / "personascore").rglob("*")
        if p.suffix in {".py", ".ts", ".tsx"}
        and not _is_test_or_generated(p)
        and not SKIP_DIRS.intersection(p.relative_to(root).parts)
    ]
    return sorted(files)


def _stretches(lines: dict[int, str], rel: str) -> list[Finding]:
    """Findings for each run of more than MAX_GAP "code" lines, from {line number: "code" | "comment"} in order.

    Lines missing from the mapping (blank, closers, excluded regions) are transparent: they neither count nor
    break a run.
    """
    found: list[Finding] = []
    run_start, run = 0, 0
    for number in sorted(lines):
        if lines[number] == "comment":
            run = 0
            continue
        if run == 0:
            run_start = number
        run += 1
        # Reported once per stretch, when it first goes over the limit, at the stretch's first line.
        if run == MAX_GAP + 1:
            found.append(
                Finding(CHECK, rel, run_start, "long-uncommented", f"more than {MAX_GAP} statements with no comment")
            )
    return found


def findings_in_python(source: str, rel: str) -> list[Finding]:
    """Long uncommented stretches inside the functions of one Python file."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        # ruff reports syntax errors; one broken file must not hide every other finding.
        return []
    bodies: list[tuple[int, int]] = []
    docstrings: set[int] = set()
    docstring_nodes: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            # The body only: the `def` line and its decorators are not logic to explain.
            bodies.append((node.body[0].lineno, node.end_lineno or node.body[-1].lineno))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.Module) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docstrings.update(range(first.lineno, (first.end_lineno or first.lineno) + 1))
                docstring_nodes.add(id(first))

    def in_body(line: int) -> bool:
        return any(start <= line <= end for start, end in bodies)

    # tokenize, not a text search, so a "#" inside a string is not taken for a comment.
    comments = {
        tok.start[0] for tok in tokenize.generate_tokens(io.StringIO(source).readline) if tok.type == tokenize.COMMENT
    }
    kinds: dict[int, str] = {}
    # Each statement counts once, on its first line, however many lines its expression spans.
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and id(node) not in docstring_nodes and in_body(node.lineno):
            kinds[node.lineno] = "code"
    # Comments win over code on the same line: a trailing comment explains the statement it ends.
    for number in comments | docstrings:
        if in_body(number):
            kinds[number] = "comment"
    # Each top-level function or method is measured on its own, so a stretch never runs on from the end of one into
    # the start of the next. A nested function lies inside its parent's range and is measured with it.
    found: list[Finding] = []
    for start, end in _outermost(bodies):
        found += _stretches({n: k for n, k in kinds.items() if start <= n <= end}, rel)
    return found


def _outermost(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The line ranges not inside another one, in order: the bodies of top-level functions and methods."""
    out: list[tuple[int, int]] = []
    # Sorted by start, widest first, so a range inside the last kept one is always seen after it.
    for start, end in sorted(ranges, key=lambda r: (r[0], -r[1])):
        if out and start <= out[-1][1]:
            continue
        out.append((start, end))
    return out


def findings_in_typescript(source: str, rel: str) -> list[Finding]:
    """Long uncommented stretches in one TypeScript or TSX file (imports excluded)."""
    kinds: dict[int, str] = {}
    in_block = False
    in_import = False
    for number, line in enumerate(source.splitlines(), start=1):
        stripped = line.strip()
        # Inside a /* ... */ that started on an earlier line: a comment line until it closes.
        if in_block:
            kinds[number] = "comment"
            in_block = "*/" not in stripped
            continue
        # A multi-line import runs until the line that names its module.
        if in_import or stripped.startswith(("import ", "export * from")):
            in_import = not re.search(r"""from\s+["'][^"']+["'];?\s*$|^import\s+["']""", stripped)
            continue
        if not stripped or _CLOSER.match(stripped):
            continue
        opens = stripped.rfind("/*")
        if opens != -1 and stripped.find("*/", opens) == -1:
            # A block comment opens here and closes on a later line.
            in_block = True
            kinds[number] = "comment"
        elif "/*" in stripped or _LINE_COMMENT.search(stripped):
            kinds[number] = "comment"
        elif stripped.endswith((";", "{")):
            # A statement's last line, or a block opening (a function, an if, a loop): the units of logic. Object
            # fields, parameters and JSX lines end otherwise and are left out, as Python counts a statement once.
            kinds[number] = "code"
    return _stretches(kinds, rel)


def scan(root: Path) -> list[Finding]:
    """Every comment-density finding in the app under `root`/personascore."""
    found: list[Finding] = []
    for path in _app_files(root):
        rel = path.relative_to(root).as_posix()
        source = path.read_text(encoding="utf-8")
        found.extend(findings_in_python(source, rel) if path.suffix == ".py" else findings_in_typescript(source, rel))
    return found
