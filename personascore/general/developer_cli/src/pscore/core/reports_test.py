"""Reports render as one escaped, self-contained HTML page with a JSON twin, outside the repository."""

import json
from pathlib import Path

import pytest

from pscore.core import reports
from pscore.core.analyzers import Report
from pscore.core.ratchet import Finding

# HTML and JSON rendering of in-memory reports into tmp_path.
pytestmark = pytest.mark.unit


def sample() -> list[Report]:
    return [
        Report(
            "complexity",
            "Complexity",
            "1 function above the limit",
            findings=[Finding("complexity", "personascore/a.py", 4, "cyclomatic", "parse<T> has complexity 30")],
            rows=[{"path": "personascore/a.py", "maintainability": 12.5, "rank": "B"}],
        ),
        Report("graph", "Import graph", "2 units", rows=[{"from": "a/backend", "to": "b/backend", "imports": 1}]),
    ]


def test_html_has_every_report_and_escapes_content():
    """Every report gets a section; finding text is escaped; the unit graph is drawn with Mermaid."""
    page = reports.render_html(sample(), worktree="wt")
    assert 'id="complexity"' in page, "missing the complexity section"
    assert 'id="graph"' in page, "missing the graph section"
    assert "parse&lt;T&gt;" in page, "finding text must be HTML-escaped"
    assert "parse<T>" not in page, "raw angle brackets from findings must not reach the page"
    assert 'class="mermaid"' in page, "the graph report must render as a Mermaid chart"


def test_write_html_writes_the_page_and_its_json_twin(tmp_path: Path):
    """The page and a JSON copy of every report are written to the given folder, which is created if needed."""
    folder = tmp_path / "reports"
    page = reports.write_html(sample(), folder, worktree="wt")
    assert page == folder / "quality-report.html", f"unexpected page path {page}"
    assert page.read_text(encoding="utf-8").startswith("<!doctype html>"), "the page must be a full HTML document"
    twin = json.loads((folder / "quality-report.json").read_text(encoding="utf-8"))
    assert [r["name"] for r in twin] == ["complexity", "graph"], f"unexpected JSON twin: {twin}"
