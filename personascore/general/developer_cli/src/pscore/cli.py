"""Entry point for Persona Score workflows, local installation, and repository development."""

from __future__ import annotations

import json
import os
import tempfile
import time
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from pscore import checks, deps, dev, docs_links, env, gates, practices, product, public_api, workflow
from pscore.core import affected, coverage, testscan, testtags
from pscore.core.errors import UsageError
from pscore.ui import browser

LOCAL = "Local installation"
DEVELOPMENT = "Repository development"
app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help=(
        "Work with Persona Score projects, personas, and scores from your terminal.\n\n"
        "Hosted account: start with `pscore login`, then run `pscore workspace list`.\n\n"
        "Local setup: start with `pscore install`, then run `pscore doctor`.\n\n"
        "Run `pscore COMMAND --help` for arguments and options."
    ),
)
generate_app = typer.Typer(no_args_is_help=True, help="Regenerate files that are derived from the code.")
db_app = typer.Typer(no_args_is_help=True, help="Manage the configured data store.")
config_app = typer.Typer(no_args_is_help=True, help="Inspect and initialize the installation configuration.")
docs_app = typer.Typer(no_args_is_help=True, help="Check repository documentation.")
app.add_typer(generate_app, name="generate", rich_help_panel=DEVELOPMENT)
app.add_typer(db_app, name="db", rich_help_panel=LOCAL)
app.add_typer(config_app, name="config", rich_help_panel=LOCAL)
app.add_typer(docs_app, name="docs", rich_help_panel=DEVELOPMENT)
judges_app = typer.Typer(no_args_is_help=True, help="Measure Judge configurations.")
app.add_typer(judges_app, name="judges", rich_help_panel=DEVELOPMENT)


@judges_app.command(
    "benchmark", context_settings={"allow_extra_args": True, "ignore_unknown_options": True}, add_help_option=False
)
def judge_benchmark(context: typer.Context) -> None:
    """Measure synthetic scorecards using the configured grading providers."""
    raise typer.Exit(
        env.run(["uv", "run", "python", "-m", "personascore.scorecards.backend.judge_benchmark", *context.args])
    )


app.command(rich_help_panel=DEVELOPMENT)(deps.deps)
app.add_typer(practices.design, name="design", rich_help_panel=DEVELOPMENT)
app.add_typer(practices.evals, name="evals", rich_help_panel=DEVELOPMENT)
app.add_typer(workflow.ui, name="ui", rich_help_panel=DEVELOPMENT)
app.add_typer(workflow.analyze, name="analyze", rich_help_panel=DEVELOPMENT)
product.register(app)

APP_PATH = "personascore"
BACKEND_WORKERS = ("-n", "auto", "--maxprocesses=4")
CLI_PATH = "personascore/general/developer_cli"
VITE_CONFIG = "personascore/general/frontend/vite.config.ts"
# Oxfmt gets the TypeScript sources as a glob it expands itself, so it never rewrites JSON, CSS or Markdown.
WEB_SOURCES = "personascore/**/*.{ts,tsx}"


@app.callback()
def configure(
    config: Annotated[Path | None, typer.Option(help="Installation TOML file, relative to this directory.")] = None,
    overrides: Annotated[list[str] | None, typer.Option("--set", help="Override a non-secret section.key=value.")] = None,
) -> None:
    """Carry one set of installation overrides to every local process started by the command."""
    if selected := config or os.environ.get("PSCORE_CONFIG"):
        try:
            path = Path(selected).expanduser()
        except RuntimeError as error:
            raise typer.BadParameter(
                "Cannot expand the home directory. Give an explicit path.", param_hint="--config"
            ) from error
        os.environ["PSCORE_CONFIG"] = str(path.absolute())
    if overrides:
        if any("\n" in value or "\r" in value for value in overrides):
            raise typer.BadParameter("Use one line per setting.", param_hint="--set")
        os.environ["PSCORE_OVERRIDES"] = "\n".join(overrides)


class ConfigRole(StrEnum):
    """Settings roles accepted by the installation resolver."""

    installation = "installation"
    api = "api"
    worker = "worker"
    capture = "capture"
    client = "client"


@config_app.command()
def show(
    role: Annotated[
        ConfigRole, typer.Option(help="Settings role. API and worker share installation settings.")
    ] = ConfigRole.installation,
) -> None:
    """Show effective settings and their winning sources, with credentials redacted."""
    args = ["--role", role.value] if role != ConfigRole.installation else []
    raise typer.Exit(env.run(env.config_command("show", *args)))


@config_app.command()
def validate(
    role: Annotated[ConfigRole, typer.Option(help="Settings role to validate.")] = ConfigRole.installation,
) -> None:
    """Check a role's configuration offline."""
    raise typer.Exit(env.run(env.config_command("validate", "--role", role.value)))


@config_app.command()
def init() -> None:
    """Create the selected TOML file without overwriting any existing file."""
    raise typer.Exit(env.run(env.config_command("init")))


@config_app.command()
def reference() -> None:
    """Print the Markdown settings reference generated from the same schema."""
    raise typer.Exit(env.run(env.config_command("reference")))


class Part(StrEnum):
    """The three test suites, by where their code lives."""

    backend = "backend"
    frontend = "frontend"
    cli = "cli"


Step = tuple[str, Callable[[], int]]


def tool(cmd: list[str], *, in_cli: bool = False) -> Callable[[], int]:
    """A step that runs one tool, from the repository root or from the CLI's own project."""
    return lambda: env.run(cmd, cwd=env.CLI_PROJECT if in_cli else env.REPO_ROOT)


def pnpm(*args: str) -> Callable[[], int]:
    """A step that runs the pinned pnpm with these arguments."""
    return tool([*env.pnpm(), *args])


def run_steps(steps: list[Step]) -> list[str]:
    """Run every step, announcing each, and return the names of those that failed."""
    failed: list[str] = []
    for name, step in steps:
        typer.secho(f"\n▸ {name}", bold=True)
        started = time.monotonic()
        code = step()
        took = f"{time.monotonic() - started:.1f}s"
        if code:
            failed.append(name)
            typer.secho(f"  failed ({took})", fg=typer.colors.RED)
        else:
            typer.secho(f"  ok ({took})", fg=typer.colors.GREEN)
    return failed


def finish(failed: list[str], what: str) -> None:
    """Report the outcome of a run of steps and exit non-zero if any failed."""
    if failed:
        typer.secho(f"\n{what} failed: {', '.join(failed)}", fg=typer.colors.RED, bold=True)
        raise typer.Exit(1)
    typer.secho(f"\n{what} passed.", fg=typer.colors.GREEN, bold=True)


def report(findings: list[checks.Finding]) -> int:
    """Print a rule's findings and return its exit code: 1 if there are any."""
    for finding in findings:
        typer.echo(f"  {finding}")
    return 1 if findings else 0


def documentation_links() -> int:
    """Report broken local links in tracked and new Markdown files."""
    root = env.REPO_ROOT
    return report(docs_links.check(root, docs_links.sources(root)))


@docs_app.command("check")
def check_documentation() -> None:
    """Check local Markdown links without contacting external sites."""
    finish(run_steps([("documentation links", documentation_links)]), "Documentation check")


def rule_steps() -> list[Step]:
    """The repository's own rules (see pscore.checks)."""
    repo, package = env.REPO_ROOT, env.PACKAGE
    layers = checks.load_layers(repo / "pyproject.toml")
    return [
        ("layer boundaries", lambda: report(checks.check_boundaries(repo, package, layers))),
        ("screen design coverage", lambda: env.run([str(repo / "pscore"), "design", "check"])),
        ("documentation links", documentation_links),
        ("test layout", lambda: report(checks.check_test_layout(repo, package))),
        ("web test tags", lambda: report(checks.check_web_test_tags(repo, package, repo / "test-tags.toml"))),
    ]


def lint_steps(*, tighten: bool = False) -> list[Step]:
    """Every static check, Python first."""
    return [
        ("ruff", tool(["uv", "run", "ruff", "check", APP_PATH])),
        ("ruff format", tool(["uv", "run", "ruff", "format", "--check", APP_PATH, "--exclude", CLI_PATH])),
        ("basedpyright", tool(["uv", "run", "basedpyright", APP_PATH])),
        ("ruff (cli)", tool(["uv", "run", "ruff", "check", "src"], in_cli=True)),
        ("ruff format (cli)", tool(["uv", "run", "ruff", "format", "--check", "src"], in_cli=True)),
        ("public API contract", public_api.check),
        *rule_steps(),
        ("quality ratchets", lambda: gates.quality(tighten=tighten)),
        ("test tags", gates.tag_checks),
        ("repository-only data access", gates.data_checks),
        ("design tokens", gates.token_checks),
        ("UI kit rules", pnpm("exec", "vitest", "run", "--config", VITE_CONFIG, "ui/kit_test.ts")),
        ("oxlint", pnpm("run", "lint")),
        ("tsc", pnpm("run", "typecheck")),
        ("stylelint", pnpm("run", "lint:css")),
        ("oxfmt", pnpm("exec", "oxfmt", "--check", WEB_SOURCES)),
    ]


def test_steps(parts: list[Part], marker: str | None, paths: list[str]) -> list[Step]:
    """The test suites to run: all three by default, or the ones `--part` names."""
    chosen = parts or list(Part)
    registry = testtags.load(env.REPO_ROOT)
    expr = testtags.combine([marker or ""], registry)
    select = ["-m", testtags.to_pytest(expr)] if expr else []
    steps: list[Step] = []
    if Part.backend in chosen:
        steps.append(("backend tests (pytest)", tool(["uv", "run", "pytest", *BACKEND_WORKERS, *select, *paths])))
    if Part.frontend in chosen:
        tags = ["--tags-filter", testtags.to_vitest(expr), "--passWithNoTests"] if expr else []
        steps.append(("frontend tests (vitest)", pnpm("exec", "vitest", "run", "--config", VITE_CONFIG, *tags, *paths)))
    if Part.cli in chosen:
        steps.append(("cli tests (pytest)", tool(["uv", "run", "pytest", *select, *paths], in_cli=True)))
    return steps


def test_paths(paths: list[str], part: Part) -> list[str]:
    """Resolve caller-relative paths before changing to a suite's directory."""
    suite_dir = env.CLI_PROJECT if part == Part.cli else env.REPO_ROOT
    if Path.cwd() == suite_dir:
        return paths
    resolved = []
    for value in paths:
        path, separator, test = value.partition("::")
        candidate = Path(path)
        resolved.append(f"{candidate.resolve()}{separator}{test}" if candidate.exists() else value)
    return resolved


@app.command(rich_help_panel=LOCAL)
def install() -> None:
    """Set up a checkout: create `.env` if missing, then install the Python and web dependencies and the browser.

    Install uv and Node.js first. Persona Score uses pnpm to install the web dependencies and Playwright to install
    Chromium for page capture. You can run install again to pick up dependency changes.
    """
    created = not env.ENV_FILE.exists()
    env.ensure_env()
    typer.echo(f"{'Created' if created else 'Kept'} {env.ENV_FILE.name}")
    failed = run_steps(
        [
            ("git commit policy", workflow.install_hooks),
            ("python dependencies (uv sync)", tool(["uv", "sync"])),
            ("web dependencies (pnpm install)", pnpm("install", "--frozen-lockfile")),
            ("capture browser (playwright install chromium)", tool(["uv", "run", "playwright", "install", "chromium"])),
        ]
    )
    finish(failed, "Install")


@app.command(name="dev", rich_help_panel=LOCAL)
def dev_command(
    detach: Annotated[bool, typer.Option("--detach", help="Start in the background and return once both answer.")] = False,
    port: Annotated[
        int | None,
        typer.Option(
            "--port",
            min=1,
            max=65535,
            help="Serve the web app on this port in the foreground. The API keeps its configured port when available.",
        ),
    ] = None,
) -> None:
    """Start the API and the web app locally. Uses the configured data backend (see README.md)."""
    if detach and port is not None:
        raise typer.BadParameter(
            "Set PSCORE_WEB_PORT in your installation configuration when using --detach.", param_hint="--port"
        )
    try:
        env.ensure_env()
        ports = dev.choose_ports(port)
        web = f"http://localhost:{ports.web}"
        if not detach:
            dev.check_ports(ports)
            typer.echo(f"Starting the API and the web app. Open {web} (Ctrl-C stops both.)")
            raise typer.Exit(dev.run_foreground(ports))
        _, not_ready = dev.start_detached(ports)
    except (dev.StartError, OSError) as exc:
        typer.echo(f"Could not start the dev servers. {exc}", err=True)
        raise typer.Exit(1) from exc
    if not_ready:
        logs = dev.LOG_DIR.relative_to(env.REPO_ROOT)
        typer.echo(f"Did not come up: {', '.join(not_ready)}. See {logs}/.", err=True)
        raise typer.Exit(1)
    typer.echo(f"Running in the background at {web}. `pscore stop` ends it; logs are in .local/logs/.")


@app.command(rich_help_panel=LOCAL)
def stop() -> None:
    """Stop the dev servers that `pscore dev --detach` started."""
    try:
        stopped = dev.stop()
    except (dev.StartError, OSError) as exc:
        typer.echo(f"Could not stop the dev servers. {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Stopped: {', '.join(stopped)}." if stopped else "Nothing was running.")


@app.command(rich_help_panel=LOCAL)
def status() -> None:
    """Say whether the dev servers answer, and on which ports."""
    for server in dev.servers():
        typer.echo(f"{server.name:4} {'up' if dev.answers(server.url) else 'down':5} {server.url}")


@app.command(name="test", rich_help_panel=DEVELOPMENT)
def run_tests(
    paths: Annotated[
        list[str] | None, typer.Argument(help="Test files or folders, relative to the current directory.")
    ] = None,
    part: Annotated[list[Part] | None, typer.Option("--part", help="Suite to run. Repeat for several.")] = None,
    profile: Annotated[str | None, typer.Option(help="Test selection from test-tags.toml.")] = None,
    marker: Annotated[
        str | None, typer.Option("-m", "--tags", help="Tag expression from test-tags.toml, e.g. 'unit'.")
    ] = None,
) -> None:
    """Run backend, frontend and CLI tests. Select one suite with --part when passing paths.

    Use --profile edit for changed modules, commit for affected modules, or wide for fast unit and component tests
    across the repository.
    """
    if paths and (part is None or len(part) != 1):
        raise typer.BadParameter("Name one suite when passing paths: backend, frontend or cli.", param_hint="--part")
    if paths and profile:
        raise typer.BadParameter("Use a profile or pass explicit paths.", param_hint="--profile")
    registry = testtags.load(env.REPO_ROOT)
    if marker and marker.strip():
        try:
            testtags.check_names(testtags.parse_expr(marker), registry)
        except UsageError as exc:
            raise typer.BadParameter(str(exc), param_hint="--tags") from exc
    if not profile:
        caller_paths = test_paths(paths, part[0]) if paths and part else []
        finish(run_steps(test_steps(part or [], marker, caller_paths)), "Tests")
        return
    if profile not in registry.profiles:
        raise typer.BadParameter(f"Choose from {', '.join(registry.profiles)}.", param_hint="--profile")
    policy = registry.profiles[profile]
    selected = affected.select(env.REPO_ROOT, gates.changed(env.REPO_ROOT), depth=policy.select)
    steps: list[Step] = []
    for suite in part or list(Part):
        key = testscan.Suite(suite.value)
        if policy.select == "all" or key in selected.whole:
            chosen_paths = []
        elif key in selected.files:
            chosen_paths = [str(env.REPO_ROOT / path) for path in sorted(selected.files[key])]
        else:
            continue
        selector = " and ".join(f"({x})" for x in (marker, policy.tags) if x)
        steps.extend(test_steps([suite], selector, chosen_paths))
    if not steps:
        typer.echo(f"No tests selected by the {profile} profile. Use --profile wide to cover all modules.")
        return
    finish(run_steps(steps), "Tests")


@app.command(rich_help_panel=DEVELOPMENT)
def lint(tighten: Annotated[bool, typer.Option("--tighten", help="Record reduced quality findings.")] = False) -> None:
    """Run every static check: ruff, basedpyright, the repository's own rules, oxlint, tsc, stylelint, oxfmt."""
    finish(run_steps(lint_steps(tighten=tighten)), "Lint")


@app.command(name="format", rich_help_panel=DEVELOPMENT)
def format_command() -> None:
    """Rewrite files to the house format and apply the lint fixes that are safe."""
    steps: list[Step] = [
        ("ruff fix", tool(["uv", "run", "ruff", "check", "--fix", APP_PATH])),
        ("ruff format", tool(["uv", "run", "ruff", "format", APP_PATH, "--exclude", CLI_PATH])),
        ("ruff fix (cli)", tool(["uv", "run", "ruff", "check", "--fix", "src"], in_cli=True)),
        ("ruff format (cli)", tool(["uv", "run", "ruff", "format", "src"], in_cli=True)),
        ("oxfmt", pnpm("exec", "oxfmt", "--write", WEB_SOURCES)),
    ]
    finish(run_steps(steps), "Format")


@app.command(rich_help_panel=DEVELOPMENT)
def check(
    no_review: Annotated[bool, typer.Option("--no-review", help="Skip the advisory agent design review.")] = False,
    snapshots: Annotated[bool, typer.Option("--snapshots", help="Also compare every screen with the last version.")] = False,
    tighten: Annotated[bool, typer.Option("--tighten", help="Raise coverage floors and lower findings.")] = False,
) -> None:
    """Everything a change must pass before it is committed: lint, then all tests."""
    failed = run_steps(lint_steps(tighten=tighten))
    with tempfile.TemporaryDirectory(prefix="pscore-coverage-") as temp:
        folder = Path(temp)
        backend = folder / "backend.json"
        front = folder / "frontend"
        failed += run_steps(
            [
                (
                    "backend tests with coverage",
                    lambda: env.run(
                        [
                            "uv",
                            "run",
                            "pytest",
                            *BACKEND_WORKERS,
                            "-m",
                            "not external",
                            "--cov=personascore",
                            f"--cov-report=json:{backend}",
                        ],
                        env={**env.tool_env(), "COVERAGE_FILE": str(folder / ".coverage")},
                    ),
                ),
                (
                    "frontend tests with coverage",
                    pnpm(
                        "exec",
                        "vitest",
                        "run",
                        "--config",
                        VITE_CONFIG,
                        "--root",
                        str(env.REPO_ROOT),
                        "--tags-filter",
                        "!external",
                        *coverage.frontend_coverage_args(front),
                    ),
                ),
                *test_steps([Part.cli], None, []),
            ]
        )
        if not failed:
            measured = coverage.parse(backend, front / "coverage-summary.json", env.REPO_ROOT)
            problems = coverage.problems(measured, coverage.load_floors(env.REPO_ROOT))
            if not backend.exists() or not (front / "coverage-summary.json").exists() or not measured:
                problems.append("missing coverage reports")
            for problem in problems:
                typer.echo(problem)
            if problems:
                failed.append("coverage floors")
            else:
                env.LOCAL_DIR.mkdir(exist_ok=True)
                # Move a complete report into place so concurrent readers never see partial JSON.
                with tempfile.NamedTemporaryFile(dir=env.LOCAL_DIR, mode="w", delete=False) as report:
                    json.dump(
                        {key: {"covered": value.covered, "lines": value.lines} for key, value in measured.items()}, report
                    )
                Path(report.name).replace(env.LOCAL_DIR / "coverage.json")
                if tighten:
                    coverage.tighten(env.REPO_ROOT, measured)
    if snapshots or os.environ.get("GITHUB_ACTIONS") == "true" or browser.touches_ui(gates.changed(env.REPO_ROOT)):
        failed += run_steps(
            [("browser accessibility and layout", lambda: browser.run(compare=snapshots, design_review=not no_review))]
        )
    finish(failed, "Check")


@app.command(rich_help_panel=DEVELOPMENT)
def build() -> None:
    """Build the web app into dist/, which the API serves when the folder exists."""
    finish(run_steps([("web build (vite)", pnpm("run", "build"))]), "Build")


@generate_app.command("public-api")
def generate_public_api() -> None:
    """Export the published customer API reference to docs/api/v1/openapi.json."""
    finish(
        run_steps([("public API", tool(["uv", "run", "python", "-m", "personascore.general.backend.api.public_schema"]))]),
        "Generate",
    )


@generate_app.command("api-types")
def generate_api_types() -> None:
    """Rewrite the web app's API types from the backend's OpenAPI schema."""
    module = "personascore.general.backend.api.typescript"
    finish(run_steps([("api types", tool(["uv", "run", "python", "-m", module]))]), "Generate")


@db_app.command("backfill-sids")
def db_backfill_sids(
    apply: Annotated[bool, typer.Option("--apply", help="Write missing identities. By default report only.")] = False,
) -> None:
    """Audit semantic IDs in the configured database and optionally allocate missing names."""
    command = ["uv", "run", "python", "-m", "personascore.general.backend.store.sid_backfill"]
    if apply:
        command.append("--apply")
    raise typer.Exit(env.run(command))


@db_app.command("calibrate-scorecards")
def db_calibrate_scorecards(
    org: Annotated[str | None, typer.Option(help="Only inspect this organization.")] = None,
    limit: Annotated[int, typer.Option(min=1, help="Maximum number of jobs to enqueue.")] = 20,
    apply: Annotated[bool, typer.Option(help="Queue calibration. By default, report pending cards only.")] = False,
) -> None:
    """Inventory or calibrate current scorecards in the configured database."""
    command = ["uv", "run", "python", "-m", "personascore.scorecards.backend.backfill", "--limit", str(limit)]
    if org:
        command.extend(["--org", org])
    if apply:
        command.append("--apply")
    raise typer.Exit(env.run(command))


@db_app.command("reset")
def db_reset(
    yes: Annotated[bool, typer.Option("--yes", help="Confirm: this deletes every project in the local database.")] = False,
) -> None:
    """Reset the configured local installation after explicit confirmation."""
    args = ["--yes"] if yes else []
    raise typer.Exit(env.run(["uv", "run", "python", "-m", "personascore.general.backend.store.reset", *args]))


@app.command(name="env", rich_help_panel=LOCAL)
def env_command() -> None:
    """Show where this checkout runs: its database name and ports. Prints no secrets."""
    raise typer.Exit(env.run(env.config_command("env")))
