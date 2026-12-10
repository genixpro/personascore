"""Showing analysis reports: in the terminal, as JSON, and as one self-contained HTML page.

The HTML report is written to the worktree's state folder in pscore's home, never into the repository:
the repository keeps current results only (rules and baselines), not the output of individual runs.
"""

from __future__ import annotations

import html
import json
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from pscore.core.analyzers import Report, mermaid
from pscore.core.ratchet import Finding

# The terminal shows the first 40 findings, enough to start work without flooding the screen; --json and the
# HTML report always carry all of them.
TERMINAL_FINDINGS = 40


STYLE = """
:root { --bg: #fbfbfa; --fg: #1d1d1b; --muted: #6b6b66; --line: #e4e3df; --accent: #2f5d8a; --warn: #a14a1a; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #161615; --fg: #ecebe7; --muted: #9b9a94; --line: #2c2c2a; --accent: #8db4dc; --warn: #e3a07a; }
}
body { background: var(--bg); color: var(--fg); font: 15px/1.5 system-ui, sans-serif; margin: 0 auto;
       max-width: 1100px; padding: 24px 16px 64px; }
h1 { font-size: 22px; margin: 0 0 4px; } h2 { font-size: 17px; margin: 32px 0 4px; }
.muted { color: var(--muted); } .summary { margin: 0 0 8px; }
nav a { color: var(--accent); margin-right: 12px; text-decoration: none; }
table { border-collapse: collapse; width: 100%; font-size: 13px; margin: 8px 0; }
th, td { border-bottom: 1px solid var(--line); padding: 4px 8px; text-align: left; vertical-align: top; }
th { color: var(--muted); font-weight: 600; } td.num { text-align: right; font-variant-numeric: tabular-nums; }
code { font: 12px ui-monospace, monospace; } details { margin: 4px 0; } summary { cursor: pointer; }
.note { color: var(--warn); } .table-wrap { overflow-x: auto; }
"""


def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    """An HTML table; numbers are right-aligned in tabular figures, everything else is escaped text."""
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    # Numbers need no escaping; every other value comes from source files or tool output and is escaped.
    body = "".join(
        "<tr>"
        + "".join(
            f'<td class="num">{v}</td>' if isinstance(v, int | float) else f"<td>{html.escape(str(v))}</td>" for v in row
        )
        + "</tr>"
        for row in rows
    )
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def render_html(reports: Sequence[Report], *, worktree: str) -> str:
    """One self-contained page with every report: summaries, findings by file, tables and the unit graph."""
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    nav = "".join(f'<a href="#{r.name}">{html.escape(r.title)}</a>' for r in reports)
    sections: list[str] = []
    for report in reports:
        parts = [
            f'<h2 id="{report.name}">{html.escape(report.title)}</h2>',
            f'<p class="summary">{html.escape(report.summary)}</p>',
        ]
        parts += [f'<p class="note">{html.escape(n)}</p>' for n in report.notes]
        # The unit dependency graph is drawn client-side by Mermaid from text the analyzer produced (analyzers.mermaid).
        if report.name == "graph" and report.rows:
            parts.append(f'<pre class="mermaid">{html.escape(mermaid(report))}</pre>')
        if report.findings:
            by_file: dict[str, list[Finding]] = defaultdict(list)
            for f in report.findings:
                by_file[f.path].append(f)
            # Files with the most findings first, collapsed in <details>, so the worst hot spots are at the top.
            for path, items in sorted(by_file.items(), key=lambda kv: -len(kv[1])):
                rows = [(f.line, f.rule, f.message) for f in items]
                parts.append(
                    f"<details><summary><code>{html.escape(path)}</code> "
                    f'<span class="muted">({len(items)})</span></summary>{_table(["line", "rule", "message"], rows)}'
                    "</details>"
                )
        if report.rows:
            keys = list(report.rows[0])
            parts.append(_table(keys, [[r[k] for k in keys] for r in report.rows]))
        sections.append("\n".join(parts))
    mermaid_js = (
        # An exact Mermaid version from a CDN rather than a vendored copy: the report lives outside the repository
        # (module docstring), and pinning keeps the rendering stable. The theme follows the viewer's colour scheme.
        '<script type="module">import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.esm.min.mjs";'
        "mermaid.initialize({ startOnLoad: true, theme: matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : "
        "'default' });</script>"
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Code quality report</title>'
        f"<style>{STYLE}</style></head><body><h1>Code quality report</h1>"
        f'<p class="muted">{html.escape(worktree)} · {stamp}</p><nav>{nav}</nav>'
        + "\n".join(sections)
        + mermaid_js
        + "</body></html>"
    )


def write_html(reports: Sequence[Report], folder: Path, *, worktree: str) -> Path:
    """Write the HTML report (and its JSON twin) into `folder`; return the HTML file's path."""
    folder.mkdir(parents=True, exist_ok=True)
    page = folder / "quality-report.html"
    page.write_text(render_html(reports, worktree=worktree), encoding="utf-8")
    # The JSON twin carries the same data for scripts and agents, next to the page people read.
    (folder / "quality-report.json").write_text(
        json.dumps([r.to_json() for r in reports], indent=2, default=str), encoding="utf-8"
    )
    return page
