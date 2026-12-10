"""Assemble the repository gates against the Persona Score app and its test registry."""

import json
import subprocess
from pathlib import Path

import typer

from pscore import env
from pscore.core import commentdensity, dataaccess, docrules, imports, ratchet, strictness, testscan, testtags
from pscore.ui import stylecheck, tokens


def changed(root: Path) -> list[str]:
    """Include committed, staged, unstaged and untracked changes relative to trunk."""

    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip("\n")

    probe = subprocess.run(["git", "merge-base", "origin/main", "HEAD"], cwd=root, capture_output=True, check=False)
    base = probe.stdout.decode().strip() if probe.returncode == 0 else "HEAD"
    paths = git("diff", "--name-only", "-z", base) + git("ls-files", "-z", "--others", "--exclude-standard")
    return sorted(set(paths.split("\0")) - {""})


def oxlint_findings(root: Path) -> list[ratchet.Finding]:
    """Collect the stricter frontend lint report without treating a broken tool as a clean tree."""
    result = subprocess.run(
        [*env.pnpm(), "exec", "oxlint", "-c", ".oxlintrc.ratchet.json", "-f", "json", "--type-aware", "personascore"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    diagnostics = json.loads(result.stdout)["diagnostics"]
    if result.returncode and not diagnostics:
        raise RuntimeError(result.stderr or "Oxlint failed without reporting diagnostics.")
    return [
        ratchet.Finding(
            "oxlint",
            item["filename"],
            (item.get("labels") or [{}])[0].get("span", {}).get("line", 0),
            item.get("code", "oxlint"),
            item["message"],
        )
        for item in diagnostics
    ]


def quality(*, tighten: bool = False, seed: bool = False) -> int:
    """Reject each new finding and require improved counts to be checked in."""
    root = env.REPO_ROOT
    groups = {rule.CHECK: rule.scan(root) for rule in (commentdensity, docrules)}
    groups["oxlint"] = oxlint_findings(root)
    groups["strict-types"] = [
        ratchet.Finding("strict-types", p.path, 1, "strict", str(p)) for p in strictness.problems(root)
    ]
    # A cycle across production files couples all its members even if each single import is legal.
    edges = {(e.source, e.target) for e in imports.scan(root) if not e.test}
    groups["import-cycles"] = [
        ratchet.Finding("import-cycles", path, 1, "cycle", ", ".join(group))
        for group in imports.cycles(edges)
        for path in group
    ]
    failed = False
    for name, found in groups.items():
        if seed and name not in ratchet.load(root):
            ratchet.record(root, name, found)
        if tighten:
            ratchet.tighten(root, name, found)
        for problem in ratchet.problems(name, found, ratchet.load(root).get(name, {})):
            typer.echo(str(problem))
            failed = True
    return int(failed)


def token_checks() -> int:
    """Reject stale generated tokens, contrast below the design's minimum and breaches of the visual system or motion."""
    root = env.REPO_ROOT
    problems = [f"{p}: run ./pscore ui tokens" for p in tokens.stale(root)]
    problems += stylecheck.undefined_variables(env.PACKAGE)
    problems += stylecheck.visual_system_violations(env.PACKAGE)
    problems += stylecheck.motion_violations(env.PACKAGE)
    for pair in tokens.check_contrast(tokens.load(tokens.paths(root)[0])):
        if not pair.ok:
            problems.append(f"{pair.theme} {pair.text} on {pair.on}: {pair.ratio} below {pair.minimum}")
    for problem in problems:
        typer.echo(problem)
    return int(bool(problems))


def tag_checks() -> int:
    """Check levels and resource tags across Python, TypeScript and CLI tests."""
    findings = testscan.findings(env.REPO_ROOT, testtags.load(env.REPO_ROOT))
    for finding in findings:
        typer.echo(str(finding))
    return int(bool(findings))


def data_checks() -> int:
    """Detect direct database reads even when a caller avoids importing the MongoDB driver."""
    problems = dataaccess.problems(env.REPO_ROOT)
    for problem in problems:
        typer.echo(str(problem))
    return int(bool(problems))
