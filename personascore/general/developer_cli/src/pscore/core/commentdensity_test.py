"""The comment-density rule: no long stretch of logic without a comment saying why (practices.md, section 5)."""

from pathlib import Path

import pytest

from pscore.core import commentdensity as cd

# Pure functions over source text, plus one scan of a tmp_path tree.
pytestmark = pytest.mark.unit


def _py(n: int) -> str:
    """`n` distinct statements: the kind of line the rule counts."""
    return "".join(f"    x{i} = f({i})\n" for i in range(n))


def _ts(n: int) -> str:
    return "".join(f"  const x{i} = f({i});\n" for i in range(n))


def test_a_python_function_with_a_long_uncommented_stretch_is_one_finding():
    """More than MAX_GAP code lines in a row, inside a function, with no comment between them, is one finding."""
    src = f'def f():\n    """Doc."""\n{_py(cd.MAX_GAP + 1)}'
    found = cd.findings_in_python(src, "a.py")
    assert len(found) == 1, f"expected one finding for {cd.MAX_GAP + 1} uncommented lines, got {found}"
    assert found[0].line == 3, f"expected the finding at the stretch's first line (3), got {found[0].line}"


def test_a_comment_breaks_the_stretch():
    """A comment line resets the count, so two shorter stretches separated by a comment are fine."""
    half = cd.MAX_GAP // 2 + 1
    src = f'def f():\n    """Doc."""\n{_py(half)}    # Why the next step is needed.\n{_py(half)}'
    assert cd.findings_in_python(src, "a.py") == [], "expected a comment to break the stretch"


def test_trailing_comments_and_docstrings_count_as_comments():
    """A comment at the end of a code line, and a nested function's docstring, both explain what is around them."""
    body = _py(cd.MAX_GAP // 2)
    trailing = f'def f():\n    """Doc."""\n{body}    y = 1  # because\n{body}'
    nested = f'def f():\n    """Doc."""\n{body}    def g():\n        """Doc."""\n{body}'
    assert cd.findings_in_python(trailing, "a.py") == [], "expected a trailing comment to break the stretch"
    assert cd.findings_in_python(nested, "a.py") == [], "expected a nested docstring to break the stretch"


def test_blank_lines_and_closing_brackets_do_not_count():
    """Lines with nothing to explain (blank, a lone closing bracket) neither count towards nor break a stretch."""
    lines = "".join(f"    x{i} = f(\n        {i},\n    )\n\n" for i in range(cd.MAX_GAP // 2))
    src = f'def f():\n    """Doc."""\n{lines}'
    assert cd.findings_in_python(src, "a.py") == [], "expected only the code lines to count"


def test_a_stretch_does_not_run_on_from_one_function_into_the_next():
    """Two functions, each under the limit, are not one long stretch: each body is measured on its own."""
    half = cd.MAX_GAP // 2 + 1
    src = f'def f():\n    """Doc."""\n{_py(half)}\n\ndef g(x):\n{_py(half)}'
    assert cd.findings_in_python(src, "a.py") == [], "expected separate functions to be measured separately"


def test_module_level_python_is_not_measured():
    """Module-level code (constants, tables of data) is left to docstrings and judgement; the rule is about logic."""
    src = "".join(f"X{i} = {i}\n" for i in range(cd.MAX_GAP * 3))
    assert cd.findings_in_python(src, "a.py") == [], "expected module-level assignments to be ignored"


def test_typescript_counts_line_block_and_jsx_comments():
    """In TypeScript, //, /* */ and JSX {/* */} comments all break a stretch; a long bare stretch is a finding."""
    bare = f"export function f() {{\n{_ts(cd.MAX_GAP + 1)}}}\n"
    assert len(cd.findings_in_typescript(bare, "a.ts")) == 1, "expected one finding for an uncommented stretch"
    half = _ts(cd.MAX_GAP // 2 + 1)
    for comment in ("  // why\n", "  /* why */\n", "  /*\n   * why\n   */\n", "  {/* why */}\n", "  x(); // why\n"):
        src = f"export function f() {{\n{half}{comment}{half}}}\n"
        assert cd.findings_in_typescript(src, "a.tsx") == [], f"expected {comment.strip()!r} to break the stretch"


def test_typescript_imports_are_not_measured():
    """A long import block is not logic."""
    src = "".join(f'import {{ x{i} }} from "./m{i}";\n' for i in range(cd.MAX_GAP * 2))
    assert cd.findings_in_typescript(src, "a.ts") == [], "expected imports to be ignored"


def test_a_url_in_a_string_is_not_a_comment():
    """`https://` inside a string must not be read as a // comment, or it would hide a stretch."""
    lines = "".join(f'  const u{i} = "https://example.com/{i}";\n' for i in range(cd.MAX_GAP + 1))
    assert len(cd.findings_in_typescript(f"function f() {{\n{lines}}}\n", "a.ts")) == 1, "expected a finding"


def test_scan_skips_tests_and_generated_files(tmp_path: Path):
    """Tests are held to docstrings, and generated files cannot be commented by hand, so neither is scanned."""
    app = tmp_path / "personascore" / "m"
    app.mkdir(parents=True)
    long_fn = f'def f():\n    """Doc."""\n{_py(cd.MAX_GAP + 1)}'
    (app / "a.py").write_text(long_fn)
    (app / "a_test.py").write_text(long_fn)
    (app / "schema.gen.ts").write_text(f"function f() {{\n{_ts(cd.MAX_GAP + 1)}}}\n")
    found = cd.scan(tmp_path)
    assert [f.path for f in found] == ["personascore/m/a.py"], f"expected only the app file, got {[f.path for f in found]}"


def test_a_statement_spread_over_many_lines_counts_once():
    """Building a model field by field is one statement, not one per field: there is nothing to explain per line."""
    fields = "".join(f"        f{i}=v{i},\n" for i in range(cd.MAX_GAP * 2))
    src = f'def f():\n    """Doc."""\n    return Out(\n{fields}    )\n'
    assert cd.findings_in_python(src, "a.py") == [], "expected a long keyword-argument call to count as one line"


def test_typescript_object_literals_parameters_and_jsx_are_not_statements():
    """Lines that do not end a statement or open a block (object fields, parameters, JSX attributes) do not count."""
    fields = "".join(f"    f{i}: v{i},\n" for i in range(cd.MAX_GAP * 2))
    params = "".join(f"  p{i},\n" for i in range(cd.MAX_GAP * 2))
    jsx = "".join(f"      a{i}={{v{i}}}\n" for i in range(cd.MAX_GAP * 2))
    src = f"export function F({{\n{params}}}) {{\n  return {{\n{fields}  }};\n}}\nconst e = (\n    <X\n{jsx}    />\n);\n"
    assert cd.findings_in_typescript(src, "a.tsx") == [], "expected literals, parameters and JSX to be ignored"
