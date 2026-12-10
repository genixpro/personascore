"""Analyzer parsers turn each tool's report into findings and rows, and the graph renders as Mermaid and DOT."""

from pathlib import Path

import pytest

from pscore.core import analyzers
from pscore.core.analyzers import Report

# Parsers and renderers of tool reports, fed in-memory text.
pytestmark = pytest.mark.unit


def test_vulture_keeps_definite_items_and_drops_unsure_variables():
    """Functions, methods and certain variables are reported; unsure unused variables (model fields) are not."""
    text = (
        "personascore/a.py:10: unused function 'old' (60% confidence)\n"
        "personascore/a.py:12: unused variable 'field' (60% confidence)\n"
        "personascore/a.py:20: unused variable 'x' (100% confidence)\n"
        "not a finding line\n"
    )
    found = analyzers.parse_vulture(text)
    assert [(f.line, f.rule, f.message) for f in found] == [
        (10, "unused function", "'old' (60% confidence)"),
        (20, "unused variable", "'x' (100% confidence)"),
    ], f"unexpected vulture findings: {found}"


def test_knip_files_exports_and_dependencies_become_findings():
    """Knip's per-file issue lists map to one finding per unused file, export or dependency."""
    report = {
        "issues": [
            {"file": "personascore/x/Old.tsx", "files": True, "exports": []},
            {"file": "personascore/x/lib.ts", "exports": [{"name": "unusedFn", "line": 7}], "types": []},
            {"file": "package.json", "dependencies": [{"name": "left-pad", "line": 3}]},
        ]
    }
    code = analyzers.parse_knip(report, analyzers.KNIP_CODE, "deadcode")
    assert [(f.path, f.line, f.rule) for f in code] == [
        ("personascore/x/Old.tsx", 1, "unused file"),
        ("personascore/x/lib.ts", 7, "exports"),
    ], f"unexpected code findings: {code}"
    dependencies = analyzers.parse_knip(report, analyzers.KNIP_DEPS, "deps")
    assert [(f.path, f.message) for f in dependencies] == [("package.json", "dependencies: left-pad")], "dep missing"


def test_radon_blocks_are_named_and_unparseable_files_skipped(tmp_path: Path):
    """Methods are named Class.method, paths become repository-relative, and radon's error entries are skipped."""
    report = {
        str(tmp_path / "personascore/a.py"): [
            {"name": "run", "classname": "Engine", "lineno": 5, "complexity": 14},
            {"name": "helper", "lineno": 30, "complexity": 2},
        ],
        str(tmp_path / "personascore/broken.py"): {"error": "invalid syntax"},
    }
    parsed = analyzers.parse_radon_cc(report, tmp_path)
    assert parsed == {"personascore/a.py": [("Engine.run", 5, 14), ("helper", 30, 2)]}, f"unexpected radon parse: {parsed}"


def test_the_unit_graph_renders_as_mermaid_and_dot():
    """Each unit becomes one node and each link one labelled edge, in both formats."""
    report = Report(
        "graph",
        "Import graph",
        rows=[
            {"from": "deals/backend", "to": "ontology/backend", "imports": 3},
            {"from": "analysis/backend", "to": "ontology/backend", "imports": 9},
        ],
    )
    chart = analyzers.mermaid(report)
    assert chart.startswith("flowchart LR"), "Mermaid output must be a flowchart"
    assert chart.count("[") == 3, f"expected three nodes, got:\n{chart}"
    assert "-->|9|" in chart, f"expected the labelled edge, got:\n{chart}"
    assert '"deals/backend" -> "ontology/backend" [label=3];' in analyzers.dot(report), "expected a DOT edge"


def test_secret_scan_skips_the_cli_lockfiles_and_generated_snapshots():
    """Generated API snapshots, lockfiles and the CLI are not scanned; app source and workflows are."""
    tracked = [
        "personascore/general/backend/config.py",
        "personascore/general/backend/api/routes_snapshot/config.json",
        "personascore/general/developer_cli/src/pscore/x.py",
        "uv.lock",
        ".github/workflows/deploy.yml",
        "",
    ]
    got = analyzers.secret_scan_files(tracked)
    assert got == ["personascore/general/backend/config.py", ".github/workflows/deploy.yml"], f"scanned: {got}"
