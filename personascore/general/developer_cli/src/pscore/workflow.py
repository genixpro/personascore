"""Developer commands for generated UI assets, baseline enrollment and repository diagnostics."""

import json
from collections.abc import Callable
from pathlib import Path

import typer

from pscore import dev, env, gates, hooks
from pscore.core import analyzers, coverage, reports
from pscore.ui import browser, tokens

ui = typer.Typer(no_args_is_help=True, help="Generate and check the web UI.")
analyze = typer.Typer(no_args_is_help=True, help="Inspect module dependencies and code quality.")


@ui.command(name="tokens")
def generate_tokens() -> None:
    """Regenerate CSS and TypeScript from the design tokens and verify contrast."""
    for path, content in tokens.generate(env.REPO_ROOT).items():
        path.write_text(content, encoding="utf-8")
    raise typer.Exit(gates.token_checks())


@analyze.command()
def baseline() -> None:
    """Enroll new quality checks at today's counts. Existing counts can only tighten."""
    raise typer.Exit(gates.quality(seed=True))


def install_hooks() -> int:
    """Report a conflicting user hook without overwriting it."""
    try:
        hooks.install(env.REPO_ROOT)
    except ValueError as exc:
        typer.echo(str(exc))
        return 1
    return 0


@ui.command()
def review() -> None:
    """Run the browser gate and request design feedback on the screens changed since the last version."""
    raise typer.Exit(browser.run(design_review=True))


@ui.command(name="layout")
@ui.command()
def audit() -> None:
    """Check accessibility and shared screen layout at desktop and phone widths."""
    raise typer.Exit(browser.run())


@ui.command()
def snapshot(
    base: str | None = typer.Option(
        None, "--base", help="The version to compare with; by default where this work leaves origin/main."
    ),
) -> None:
    """Compare every screen, in both themes and at both widths, with the last version, and report what changed."""
    raise typer.Exit(browser.run(compare=True, base=base))


ANALYSES = {
    "graph": analyzers.graph,
    "architecture": analyzers.stability,
    "boundaries": analyzers.architecture,
    "deadcode": analyzers.deadcode,
    "deps": analyzers.dependencies,
    "complexity": analyzers.complexity,
    "duplication": analyzers.duplication,
    "hotspots": analyzers.hotspots,
    "security": analyzers.security,
}


def register_analysis(name: str, run: Callable[[Path], analyzers.Report]) -> None:
    """Register the same implementation for individual reports and the release review."""

    @analyze.command(name=name, help=run.__doc__)
    def command() -> None:
        """Print a complete machine-readable report."""
        typer.echo(json.dumps(run(env.REPO_ROOT).to_json(), indent=2))


for analysis_name, analyzer in ANALYSES.items():
    register_analysis(analysis_name, analyzer)


def measured_coverage() -> analyzers.Report:
    """Run the full gate and use the line counts it just measured."""
    if env.run([str(env.REPO_ROOT / "pscore"), "check"], stdout=2):
        raise typer.Exit(1)
    measured = json.loads((env.LOCAL_DIR / "coverage.json").read_text())
    return analyzers.Report(
        "coverage",
        "Line coverage by module and layer",
        rows=[
            {
                "unit": name,
                "covered": data["covered"],
                "lines": data["lines"],
                "floor": coverage.load_floors(env.REPO_ROOT).get(name),
            }
            for name, data in measured.items()
        ],
    )


@ui.command()
def gallery() -> None:
    """Serve the development component gallery from this worktree."""
    ports = dev.configured_ports()
    port = str(ports.web)
    typer.echo(f"Opening the kit gallery at http://localhost:{port}/__ui")
    raise typer.Exit(
        env.run(
            [
                *env.pnpm(),
                "exec",
                "vite",
                "--config",
                "personascore/general/frontend/vite.config.ts",
                "--port",
                port,
                "--strictPort",
                "--open",
                "/__ui",
            ],
            env=env.tool_env() | ports.environment(),
        )
    )


@analyze.command(name="coverage")
def coverage_report() -> None:
    """Measure and print per-module line coverage and floors as JSON."""
    typer.echo(json.dumps(measured_coverage().to_json(), indent=2))


@analyze.command(name="all")
def analyze_all(
    html: bool = typer.Option(False, "--html", help="Write HTML and JSON into .local/analysis."),
    security: bool = typer.Option(False, "--security", help="Query dependency advisories and scan tracked sources."),
    with_coverage: bool = typer.Option(False, "--coverage", help="Re-run tests and include measured coverage."),
) -> None:
    """Review architecture, dependencies, complexity, duplication and hotspots for a release."""
    results = [run(env.REPO_ROOT) for name, run in ANALYSES.items() if name != "security" or security]
    if with_coverage:
        results.append(measured_coverage())
    if html:
        typer.echo(reports.write_html(results, env.LOCAL_DIR / "analysis", worktree=env.REPO_ROOT.name))
    else:
        typer.echo(json.dumps([report.to_json() for report in results], indent=2))
