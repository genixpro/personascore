"""The import graph resolves Python and TypeScript imports to app files and finds cycles."""

from pathlib import Path

import pytest

from pscore.core import imports

# Import resolution on in-memory source and small files in tmp_path.
pytestmark = pytest.mark.unit


KNOWN = {
    "personascore/__init__.py",
    "personascore/deals/backend/deal.py",
    "personascore/general/backend/store/__init__.py",
    "personascore/general/backend/store/store.py",
    "personascore/general/frontend/ui/Button.tsx",
    "personascore/general/frontend/ui/index.ts",
    "personascore/documents/frontend/Cite.tsx",
    "personascore/documents/frontend/runs/Run.tsx",
}


def targets(edges: list[imports.Edge]) -> list[str]:
    return [e.target for e in edges]


def test_python_imports_resolve_to_modules_and_packages():
    """`from pkg.mod import name` resolves to mod.py; `from pkg import name` to the package's __init__."""
    source = (
        "import os\n"
        "from personascore.deals.backend.deal import Deal\n"
        "from personascore.general.backend.store import Store\n"
        "import personascore.general.backend.store.store\n"
    )
    edges = imports.python_imports(source, "personascore/analysis/backend/x.py", KNOWN)
    assert targets(edges) == [
        "personascore/deals/backend/deal.py",
        "personascore/general/backend/store/__init__.py",
        "personascore/general/backend/store/store.py",
    ], f"unexpected Python targets: {edges}"
    assert [e.line for e in edges] == [2, 3, 4], "each import must keep its line"


def test_typescript_alias_relative_and_index_imports_resolve():
    """`@/` maps to personascore/, relative paths resolve from the file, folders to index files; packages are ignored."""
    source = (
        'import { useState } from "react";\n'
        'import { Button } from "@/general/frontend/ui/Button";\n'
        'import type { X } from "@/general/frontend/ui";\n'
        'export { Run } from "./runs/Run";\n'
        'const lazy = import("../frontend/Cite");\n'
    )
    edges = imports.ts_imports(source, "personascore/documents/frontend/Screen.tsx", KNOWN)
    assert targets(edges) == [
        "personascore/general/frontend/ui/Button.tsx",
        "personascore/general/frontend/ui/index.ts",
        "personascore/documents/frontend/runs/Run.tsx",
        "personascore/documents/frontend/Cite.tsx",
    ], f"unexpected TypeScript targets: {edges}"
    assert [e.line for e in edges] == [2, 3, 4, 5], f"each import must keep its line, got {edges}"


def test_units_and_the_unit_graph_skip_tests_by_default():
    """Files map to <module>/<layer>; test imports are left out of the unit graph unless asked for."""
    assert imports.unit("personascore/documents/frontend/runs/Run.tsx") == "documents/frontend"
    assert imports.unit("personascore/conftest.py") is None, "files outside a module layer have no unit"
    edges = [
        imports.Edge("personascore/analysis/backend/a.py", "personascore/deals/backend/deal.py", 1),
        imports.Edge("personascore/analysis/backend/a_test.py", "personascore/documents/backend/d.py", 1),
    ]
    assert dict(imports.unit_graph(edges)) == {("analysis/backend", "deals/backend"): 1}, "tests must be skipped"
    assert len(imports.unit_graph(edges, tests=True)) == 2, "tests=True must include test imports"


def test_cycles_are_found_and_acyclic_chains_are_not():
    """Strongly connected groups of two or more nodes are cycles; a chain is not."""
    graph = {("a", "b"), ("b", "c"), ("c", "a"), ("c", "d"), ("d", "e")}
    assert imports.cycles(graph) == [["a", "b", "c"]], f"expected one cycle a-b-c, got {imports.cycles(graph)}"


def test_scan_reads_both_languages_and_skips_the_cli(tmp_path: Path):
    """A scan covers Python and TypeScript app files but never the developer CLI."""
    files = {
        "personascore/deals/backend/deal.py": "from personascore.deals.backend.util import x\n",
        "personascore/deals/backend/util.py": "x = 1\n",
        "personascore/deals/frontend/A.tsx": 'import { b } from "./B";\n',
        "personascore/deals/frontend/B.ts": "export const b = 1;\n",
        "personascore/general/developer_cli/src/m.py": "from personascore.deals.backend.util import x\n",
    }
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    pairs = sorted((e.source, e.target) for e in imports.scan(tmp_path))
    assert pairs == [
        ("personascore/deals/backend/deal.py", "personascore/deals/backend/util.py"),
        ("personascore/deals/frontend/A.tsx", "personascore/deals/frontend/B.ts"),
    ], f"unexpected edges: {pairs}"
