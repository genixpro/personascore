"""The analyses behind `pscore analyze`: each runs a tool (or pscore's own code) and returns a Report.

Every analysis returns the same shape, so the commands print, emit JSON and build the HTML report the
same way: a title, a one-line summary, findings (`ratchet.Finding`, so a report can become a ratcheted
gate later without changing shape) and optional table rows for measures that are not problems, such as
coverage per module or a hotspot ranking.

The tools and their settings:
- dead code: vulture (Python; tuned in pyproject.toml's [tool.vulture]) and knip (TypeScript);
- dependencies: deptry (Python; [tool.deptry]) and knip's dependency checks;
- complexity: radon for cyclomatic complexity and the maintainability index (Python), Oxlint's
  `complexity` rule (TypeScript);
- duplication: jscpd over Python and TypeScript;
- hotspots: churn from `git log` times complexity, computed here;
- security: pip-audit and `pnpm audit` (they query vulnerability databases, so they need the network),
  and detect-secrets over the tracked files;
- coverage: pytest-cov and Vitest's V8 coverage, per module.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from pscore import checks, env
from pscore.core import archmetrics, imports
from pscore.core.ratchet import Finding

CODE_FORMATS = "python,typescript,tsx"
# The developer CLI is its own project, and `*.gen.ts` files are generated (API types), so duplication there is
# not something anyone should fix by hand.
APP_EXCLUDES = ["**/node_modules/**", "**/developer_cli/**", "**/.venv/**", "**/dist/**", "**/*.gen.ts"]


@dataclass
class Report:
    """The result of one analysis."""

    name: str
    title: str
    summary: str = ""
    findings: list[Finding] = field(default_factory=list[Finding])
    rows: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    notes: list[str] = field(default_factory=list[str])

    def to_json(self) -> dict[str, Any]:
        """A JSON-ready form of the report."""
        return {
            "name": self.name,
            "title": self.title,
            "summary": self.summary,
            "findings": [
                {"check": f.check, "path": f.path, "line": f.line, "rule": f.rule, "message": f.message}
                for f in self.findings
            ],
            "rows": self.rows,
            "notes": self.notes,
        }


def _run(root: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Capture a report from a tool; each analyzer interprets its own findings exit code."""
    return subprocess.run(args, cwd=root, capture_output=True, text=True, check=False)


def _py(root: Path, tool: str) -> str:
    """Use the analyzer installed from the repository lockfile."""
    return str(root / ".venv" / "bin" / tool)


def frontend_bin(root: Path, tool: str) -> str:
    """Use the frontend tool installed from pnpm-lock.yaml."""
    return str(root / "node_modules" / ".bin" / tool)


def _rel(path: str, root: Path) -> str:
    """A tool-reported path as repository-relative POSIX text, the form findings and baselines use."""
    p = Path(path)
    return p.relative_to(root).as_posix() if p.is_absolute() else PurePosixPath(path).as_posix()


def _app_path(path: str, root: Path) -> str:
    """A path jscpd reports (absolute, or relative to the scanned personascore/ folder) as repository-relative."""
    rel = _rel(path, root)
    # jscpd is pointed at personascore/ and may report paths relative to it, without the prefix.
    return rel if rel.startswith("personascore/") else f"personascore/{rel}"


# ---------------------------------------------------------------- architecture


def graph(root: Path, *, tests: bool = False) -> Report:
    """Imports between units (`<module>/<layer>`), with the cycles among them."""
    edges = imports.scan(root)
    units = imports.unit_graph(edges, tests=tests)
    rows = [{"from": a, "to": b, "imports": n} for (a, b), n in sorted(units.items())]
    groups = imports.cycles(units)
    notes = [f"cycle between units: {' <-> '.join(g)}" for g in groups]
    summary = f"{len(edges)} imports between app files; {len(units)} unit-to-unit links; {len(groups)} unit cycle(s)"
    return Report("graph", "Import graph", summary, rows=rows, notes=notes)


def mermaid(report: Report) -> str:
    """The unit graph as a Mermaid flowchart (render it in Markdown, GitHub or the HTML report)."""
    lines = ["flowchart LR"]
    ids: dict[str, str] = {}
    for row in report.rows:
        for name in (row["from"], row["to"]):
            # Mermaid node ids cannot contain "/", so each unit gets a short generated id and its name as the label.
            ids.setdefault(name, f"n{len(ids)}")
    lines += [f'  {node}["{name}"]' for name, node in ids.items()]
    lines += [f"  {ids[r['from']]} -->|{r['imports']}| {ids[r['to']]}" for r in report.rows]
    return "\n".join(lines)


def dot(report: Report) -> str:
    """The unit graph in Graphviz DOT."""
    body = "".join(f'  "{r["from"]}" -> "{r["to"]}" [label={r["imports"]}];\n' for r in report.rows)
    return "digraph personascore {\n  rankdir=LR;\n" + body + "}\n"


def stability(root: Path) -> Report:
    """Measure package coupling, stability and the reach of changes through imports."""
    source = archmetrics.load(root)
    rows = [
        {
            "unit": m.unit,
            "incoming": m.ca,
            "outgoing": m.ce,
            "instability": round(m.instability, 3),
            "abstractness": round(m.abstractness, 3),
            "distance": round(m.distance, 3),
        }
        for m in archmetrics.unit_metrics(source)
    ]
    return Report(
        "architecture", "Package stability", f"Propagation cost {archmetrics.propagation_cost(source):.1f}%", rows=rows
    )


def architecture(root: Path) -> Report:
    """Layer and independence violations and import cycles, against the rules in pyproject.toml."""
    layers = checks.load_layers(root / "pyproject.toml")
    violations = checks.check_boundaries(root, root / "personascore", layers)
    found = [Finding("boundaries", v.path, 0, "layer", v.message) for v in violations]
    return Report("boundaries", "Architecture boundaries", f"{len(found)} violations", findings=found)


# ---------------------------------------------------------------- dead code and dependencies


def parse_vulture(text: str) -> list[Finding]:
    """Vulture's lines (`path:line: unused X 'name' (N% confidence)`), skipping unsure unused variables.

    Unused *variables* below 100% confidence are almost always Pydantic fields or attributes set for a
    framework, so they are dropped; functions, methods, classes, imports and attributes are kept.
    """
    found: list[Finding] = []
    for line in text.splitlines():
        # Split on the first two colons only: the message itself contains colons and quotes.
        parts = line.split(":", 2)
        # Not a finding line (a blank line or a warning): skip it.
        if len(parts) < 3 or not parts[1].isdigit():
            continue
        message = parts[2].strip()
        if message.startswith("unused variable") and "(100% confidence)" not in message:
            continue
        # The text before the quoted name, such as "unused function", is the rule; the name and confidence follow.
        rule = message.split("'")[0].strip() or "unused"
        found.append(Finding("deadcode", parts[0], int(parts[1]), rule, message[len(rule) :].strip()))
    return found


def _knip(root: Path) -> dict[str, Any]:
    """Knip's JSON report for the web app; shared by the dead-code and dependency analyses."""
    # --no-exit-code because findings are expected; --no-progress keeps stdout pure JSON.
    result = _run(root, [frontend_bin(root, "knip"), "--reporter", "json", "--no-progress", "--no-exit-code"])
    text = result.stdout.strip()
    # No JSON means knip itself failed (configuration, crash); raise rather than report "no findings".
    if not text.startswith("{"):
        msg = f"knip gave no JSON report: {(result.stderr or result.stdout).strip()[-1500:]}"
        raise RuntimeError(msg)
    return json.loads(text)


# knip's issue kinds split into unused code (dead-code report) and dependency problems (dependency report).
KNIP_CODE = ("files", "exports", "types", "nsExports", "nsTypes", "enumMembers", "classMembers", "duplicates")
KNIP_DEPS = ("dependencies", "devDependencies", "optionalPeerDependencies", "unlisted", "unresolved", "binaries")


def parse_knip(report: dict[str, Any], kinds: Sequence[str], check: str) -> list[Finding]:
    """Findings of the given knip issue kinds (knip's JSON reporter: one entry per file with issue lists)."""
    found: list[Finding] = []
    for issue in report.get("issues", []):
        path = issue.get("file", "")
        for kind in kinds:
            value = issue.get(kind)
            # An unused file is one finding for the whole file, not one per item.
            if kind == "files" and value:
                found.append(Finding(check, path, 1, "unused file", "no other file imports it"))
                continue
            items: list[Any] = []
            if isinstance(value, list):
                items = value
            # Some kinds are grouped by name in a dict whose values are a single item or a list; flatten either shape.
            elif isinstance(value, dict):
                items = [v for group in value.values() for v in (group if isinstance(group, list) else [group])]
            for item in items:
                # A list item (such as the names behind one duplicate export) is reported as one finding.
                if isinstance(item, list):
                    names = ", ".join(str(i.get("name", "")) for i in item if isinstance(i, dict))
                    found.append(Finding(check, path, 1, kind, f"{kind}: {names}"))
                elif isinstance(item, dict):
                    found.append(Finding(check, path, int(item.get("line") or 1), kind, f"{kind}: {item.get('name', '')}"))
    return found


def deadcode(root: Path) -> Report:
    """Unused Python code (vulture) and unused TypeScript files, exports and types (knip)."""
    vulture = _run(root, [_py(root, "vulture")])
    found = parse_vulture(vulture.stdout)
    knip = parse_knip(_knip(root), KNIP_CODE, "deadcode")
    found += knip
    summary = f"{len(found) - len(knip)} unused Python item(s); {len(knip)} unused TypeScript file(s) or export(s)"
    notes = ["Static tools cannot see code called by name; check before deleting, and tune [tool.vulture]."]
    return Report("deadcode", "Dead code", summary, findings=found, notes=notes)


def dependencies(root: Path) -> Report:
    """Python and web dependencies that are unused, undeclared or transitive (deptry, knip)."""
    # deptry writes its JSON report to a file, kept in a temporary folder so nothing lands in the repository.
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "deptry.json"
        # deptry scans the repository root, where pyproject.toml declares the dependencies and [tool.deptry] its settings.
        _run(root, [_py(root, "deptry"), ".", "--json-output", str(out)])
        raw: list[dict[str, Any]] = json.loads(out.read_text(encoding="utf-8")) if out.exists() else []
    found = [
        Finding(
            "deps",
            _rel(item["location"]["file"], root),
            int(item["location"].get("line") or 1),
            item["error"]["code"],
            item["error"]["message"],
        )
        for item in raw
    ]
    python = len(found)
    found += parse_knip(_knip(root), KNIP_DEPS, "deps")
    summary = f"{python} Python dependency issue(s); {len(found) - python} web dependency issue(s)"
    return Report("deps", "Dependency hygiene", summary, findings=found)


# ---------------------------------------------------------------- complexity, duplication, hotspots


def parse_radon_cc(report: dict[str, Any], root: Path) -> dict[str, list[tuple[str, int, int]]]:
    """Radon's `cc -j` output as path -> [(name, line, complexity)] for functions, methods and classes."""
    out: dict[str, list[tuple[str, int, int]]] = {}
    for path, raw in report.items():
        if not isinstance(raw, list):  # radon reports a file it cannot parse as {"error": ...}
            continue
        blocks: list[Any] = raw
        out[_rel(path, root)] = [
            (
                # Methods are named Class.method so the same method name in two classes stays distinct.
                str(b.get("classname", "") + "." if b.get("classname") else "") + str(b["name"]),
                int(b["lineno"]),
                int(b["complexity"]),
            )
            for b in blocks
            if "complexity" in b
        ]
    return out


def python_complexity(root: Path) -> dict[str, list[tuple[str, int, int]]]:
    """Cyclomatic complexity of every Python function in the app."""
    # `-e` takes comma-separated globs to exclude; the developer CLI is its own project.
    result = _run(root, [_py(root, "radon"), "cc", "-j", "-e", "*/developer_cli/*,*/node_modules/*", "personascore"])
    return parse_radon_cc(json.loads(result.stdout or "{}"), root)


def complexity(root: Path, *, top: int = 25, threshold: int = 10) -> Report:
    """The most complex functions (radon, Oxlint), and the Python files with the lowest maintainability index."""
    functions = python_complexity(root)
    # Tuples sort by score first, so reverse=True puts the most complex functions on top.
    ranked = sorted(
        ((score, path, line, name) for path, items in functions.items() for name, line, score in items),
        reverse=True,
    )
    findings = [
        Finding("complexity", path, line, "cyclomatic", f"{name} has complexity {score}")
        for score, path, line, name in ranked
        # Above `threshold` (10 by default, the top of radon's rank B), then cut to the `top` worst.
        if score > threshold
    ][:top]
    # `-A all` silences every rule, then `-W` turns on only complexity, at its default limit of 20 (hence "TypeScript
    # 20" in the summary); the project's own Oxlint configs are not involved.
    ts = _run(root, [frontend_bin(root, "oxlint"), "-A", "all", "-W", "eslint/complexity", "-f", "json", "personascore"])
    for item in json.loads(ts.stdout or "{}").get("diagnostics", []):
        labels = item.get("labels") or [{}]
        findings.append(
            Finding(
                "complexity", item["filename"], int(labels[0].get("span", {}).get("line", 1)), "cyclomatic", item["message"]
            )
        )
    mi = _run(root, [_py(root, "radon"), "mi", "-j", "-e", "*/developer_cli/*,*/node_modules/*", "personascore"])
    scores: dict[str, Any] = json.loads(mi.stdout or "{}")
    measured: list[tuple[float, str, str]] = []
    for path, value in scores.items():
        if isinstance(value, dict) and "mi" in value:  # a file radon cannot parse is reported as {"error": ...}
            entry: dict[str, Any] = value
            measured.append((round(float(entry["mi"]), 1), _rel(path, root), str(entry["rank"])))
    # Ascending: the lowest maintainability index, the hardest file to change, comes first.
    rows: list[dict[str, Any]] = [
        {"path": path, "maintainability": mi_score, "rank": rank} for mi_score, path, rank in sorted(measured)[:top]
    ]
    count = sum(len(items) for items in functions.values())
    summary = (
        f"{count} Python functions measured; {len(findings)} above the limit (Python {threshold}, TypeScript 20); "
        f"lowest maintainability index {rows[0]['maintainability'] if rows else 'n/a'}"
    )
    return Report("complexity", "Complexity", summary, findings=findings, rows=rows)


def duplication(root: Path, *, min_tokens: int = 70) -> Report:
    """Copy-pasted blocks across Python and TypeScript (jscpd)."""
    with tempfile.TemporaryDirectory() as tmp:
        _run(
            root,
            [
                # `min_tokens` defaults to 70, above jscpd's own default of 50, which keeps short repeats such as
                # import blocks out of the report. The JSON reporter writes into the temporary folder.
                frontend_bin(root, "jscpd"),
                "--silent",
                "--min-tokens",
                str(min_tokens),
                "--format",
                CODE_FORMATS,
                "--reporters",
                "json",
                "--output",
                tmp,
                "--ignore",
                ",".join(APP_EXCLUDES),
                "personascore",
            ],
        )
        path = Path(tmp) / "jscpd-report.json"
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    findings: list[Finding] = []
    for clone in data.get("duplicates", []):
        first, second = clone["firstFile"], clone["secondFile"]
        findings.append(
            Finding(
                "duplication",
                _app_path(first["name"], root),
                int(first["start"]),
                "clone",
                f"{clone['lines']} lines repeated at {_app_path(second['name'], root)}:{second['start']}",
            )
        )
    total = data.get("statistics", {}).get("total", {})
    summary = (
        f"{len(findings)} clone(s); {total.get('duplicatedLines', 0)} of {total.get('lines', 0)} lines "
        f"({float(total.get('percentage', 0)):.1f}%) are duplicated"
    )
    return Report("duplication", "Duplication", summary, findings=findings)


def churn(root: Path, *, since: str = "6 months ago") -> Counter[str]:
    """How many commits touched each app file since `since`."""
    # `--format=` suppresses commit headers, leaving only the file names each commit touched; each occurrence is one
    # commit's change to that file.
    result = _run(root, ["git", "log", f"--since={since}", "--name-only", "--format=", "--", "personascore"])
    return Counter(
        line.strip()
        for line in result.stdout.splitlines()
        if line.strip().endswith((".py", ".ts", ".tsx")) and "/developer_cli/" not in line
    )


def hotspots(root: Path, *, top: int = 20, since: str = "6 months ago") -> Report:
    """Files that change often and are complex: where defects and slow changes concentrate.

    The score is commits since `since` times complexity: the sum of function complexities for Python, and the
    number of non-blank lines over 10 for TypeScript (a rough stand-in, since TypeScript has no per-function
    measure here). Only files that still exist count.
    """
    commits = churn(root, since=since)
    functions = python_complexity(root)
    rows: list[dict[str, Any]] = []
    for path, changes in commits.items():
        file = root / path
        # Files deleted or renamed since still appear in history; only current files can be worked on.
        if not file.exists():
            continue
        if path.endswith(".py"):
            # At least 1, so a file with no functions still ranks by its churn rather than vanishing.
            weight = sum(score for _, _, score in functions.get(path, [])) or 1
        else:
            weight = max(1, sum(1 for line in file.read_text(encoding="utf-8").splitlines() if line.strip()) // 10)
        rows.append({"path": path, "commits": changes, "complexity": weight, "score": changes * weight})
    rows.sort(key=lambda r: r["score"], reverse=True)
    summary = f"{len(rows)} files changed since {since}; top hotspot {rows[0]['path'] if rows else 'none'}"
    return Report("hotspots", "Hotspots (churn x complexity)", summary, rows=rows[:top])


# ---------------------------------------------------------------- security and coverage


def secret_scan_files(tracked: Sequence[str]) -> list[str]:
    """The tracked files detect-secrets scans: everything but the CLI, lockfiles and generated snapshots.

    API snapshots (`routes_snapshot/`) are JSON written by a test from the app's own responses, so they
    cannot carry a pragma comment and any value in them comes from source that is scanned itself (the
    Firebase web config in config.py, say). Lockfiles hold integrity hashes, never credentials.
    """
    return [
        f for f in tracked if f and "/developer_cli/" not in f and not f.endswith(".lock") and "/routes_snapshot/" not in f
    ]


def security(root: Path) -> Report:
    """Known-vulnerable dependencies (pip-audit, pnpm audit; need the network) and secrets in tracked files."""
    findings: list[Finding] = []
    notes: list[str] = []
    # --skip-editable leaves out editable installs (the project itself), which are not published packages to look up.
    audit = _run(root, [_py(root, "pip-audit"), "--format", "json", "--progress-spinner", "off", "--skip-editable"])
    try:
        for dep in json.loads(audit.stdout)["dependencies"]:
            for vuln in dep.get("vulns", []):
                fixes = ", ".join(vuln.get("fix_versions", [])) or "no fix yet"
                findings.append(
                    Finding("security", "uv.lock", 1, vuln["id"], f"{dep['name']} {dep['version']}: fixed in {fixes}")
                )
    # pip-audit needs the network; when it cannot run it prints no JSON, and the report notes that instead of failing.
    except (KeyError, json.JSONDecodeError):
        notes.append(f"pip-audit did not run: {audit.stderr.strip()[-300:]}")
    tool = env.pnpm()
    npm = _run(root, [*tool, "audit", "--json"])
    try:
        advisories = json.loads(npm.stdout)["advisories"]
        findings.extend(
            Finding(
                "security",
                "pnpm-lock.yaml",
                1,
                str(adv.get("severity", "advisory")),
                f"{adv.get('module_name')}: {adv.get('title')} ({adv.get('url', '')})",
            )
            for adv in advisories.values()
        )
    except (KeyError, json.JSONDecodeError):
        notes.append(f"pnpm audit did not run: {npm.stderr.strip()[-300:]}")
    # Tracked files only: what is not committed is not pushed, and .env is ignored by .gitignore.
    tracked = _run(root, ["git", "ls-files", "personascore", "infrastructure", ".github", "*.toml", "*.json", "*.yaml"])
    files = secret_scan_files(tracked.stdout.splitlines())
    # Hex strings are content hashes and ids throughout the app and its fixtures, never credentials here.
    secrets = _run(root, [_py(root, "detect-secrets"), "scan", "--disable-plugin", "HexHighEntropyString", *files])
    for path, hits in json.loads(secrets.stdout or "{}").get("results", {}).items():
        findings += [
            Finding("security", path, int(h.get("line_number", 1)), "secret", f"possible {h.get('type', 'secret')}")
            for h in hits
        ]
    by_kind = Counter("secret" if f.rule == "secret" else "vulnerability" for f in findings)
    summary = f"{by_kind['vulnerability']} vulnerable dependency advisory(ies); {by_kind['secret']} possible secret(s)"
    return Report("security", "Security", summary, findings=findings, notes=notes)
