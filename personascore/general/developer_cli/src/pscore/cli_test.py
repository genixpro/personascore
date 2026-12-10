"""The commands as a developer types them, with the tools they start replaced by a recorder."""

import pytest
from typer.testing import CliRunner

from pscore import cli, env

runner = CliRunner()


@pytest.fixture
def calls(monkeypatch, tmp_path):
    """Every tool a command starts, as (command, folder), with all of them succeeding."""
    seen: list[tuple[list[str], str]] = []

    def fake_run(cmd, *, cwd=env.REPO_ROOT, env=None):
        seen.append((cmd, cwd.name))
        return 0

    monkeypatch.setattr(env, "run", fake_run)
    monkeypatch.setattr(env.shutil, "which", lambda _: "/usr/bin/pnpm")
    monkeypatch.setattr(env, "ENV_FILE", tmp_path / ".env")
    for name in env.DEFAULT_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("MONGODB_DB", raising=False)
    monkeypatch.setattr(cli.workflow, "install_hooks", lambda: 0)
    return seen


def commands(calls) -> list[str]:
    return [" ".join(cmd) for cmd, _ in calls]


@pytest.mark.component
def test_test_runs_all_three_suites_by_default(calls):
    result = runner.invoke(cli.app, ["test"])
    assert result.exit_code == 0, result.output
    assert commands(calls) == [
        "uv run pytest -n auto --maxprocesses=4 -m not external",
        "pnpm exec vitest run --config personascore/general/frontend/vite.config.ts"
        " --tags-filter !external --passWithNoTests",
        "uv run pytest -m not external",
    ]
    # The CLI's tests run from its own project, the others from the repository root.
    assert [folder for _, folder in calls] == [env.REPO_ROOT.name, env.REPO_ROOT.name, "developer_cli"]


@pytest.mark.component
def test_a_tag_expression_selects_in_every_suite(calls):
    runner.invoke(cli.app, ["test", "-m", "unit and not slow"])
    assert commands(calls) == [
        "uv run pytest -n auto --maxprocesses=4 -m ((unit and not slow) and not external)",
        "pnpm exec vitest run --config personascore/general/frontend/vite.config.ts"
        " --tags-filter ((unit && !slow) && !external)"
        " --passWithNoTests",
        "uv run pytest -m ((unit and not slow) and not external)",
    ]


@pytest.mark.component
def test_paths_go_to_the_one_named_suite(calls):
    result = runner.invoke(cli.app, ["test", "--part", "backend", "personascore/workspace"])
    assert result.exit_code == 0, result.output
    assert commands(calls) == ["uv run pytest -n auto --maxprocesses=4 -m not external personascore/workspace"]


@pytest.mark.component
def test_paths_without_a_suite_are_refused(calls):
    result = runner.invoke(cli.app, ["test", "personascore/workspace"])
    assert result.exit_code == 2
    assert "--part" in result.output
    assert calls == []


@pytest.mark.component
def test_a_failing_step_does_not_stop_the_rest_and_fails_the_command(monkeypatch, calls):
    def failing_ruff(cmd, *, cwd=env.REPO_ROOT, env=None):
        calls.append((cmd, cwd.name))
        return 1 if cmd[:4] == ["uv", "run", "ruff", "check"] else 0

    monkeypatch.setattr(env, "run", failing_ruff)
    monkeypatch.setattr(cli, "rule_steps", list)
    # The gates scan the real repository and start oxlint themselves, outside env.run, so the fake
    # pnpm path from the fixture would reach the operating system. This test is only about step order.
    monkeypatch.setattr(cli.gates, "quality", lambda **_: 0)
    monkeypatch.setattr(cli.gates, "tag_checks", lambda: 0)
    monkeypatch.setattr(cli.gates, "token_checks", lambda: 0)
    result = runner.invoke(cli.app, ["lint"])
    assert result.exit_code == 1
    assert "Lint failed: ruff, ruff (cli)" in result.output
    # Every later step still ran, down to the web checks.
    assert commands(calls)[-1] == "pnpm exec oxfmt --check personascore/**/*.{ts,tsx}"


@pytest.mark.component
def test_check_is_lint_then_every_test_suite(monkeypatch, calls):
    monkeypatch.setattr(cli, "rule_steps", list)
    monkeypatch.setattr(cli.gates, "quality", lambda **_: 0)
    monkeypatch.setattr(cli.gates, "tag_checks", lambda: 0)
    monkeypatch.setattr(cli.gates, "token_checks", lambda: 0)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(cli.gates, "changed", lambda _: [])
    result = runner.invoke(cli.app, ["check"])
    ran = commands(calls)
    assert ran[0] == "uv run ruff check personascore"
    assert "-n auto --maxprocesses=4" in ran[-3]
    assert "--cov=personascore" in ran[-3]
    assert "--coverage.enabled" in ran[-2]
    assert ran[-1] == "uv run pytest -m not external"
    assert result.exit_code == 1
    assert "missing coverage reports" in result.output


@pytest.mark.component
def test_install_creates_env_and_installs_the_dependencies_and_the_capture_browser(calls):
    result = runner.invoke(cli.app, ["install"])
    assert result.exit_code == 0, result.output
    assert env.parse_env(env.ENV_FILE.read_text()) == env.DEFAULT_ENV
    assert commands(calls) == ["uv sync", "pnpm install --frozen-lockfile", "uv run playwright install chromium"]


@pytest.mark.component
def test_generate_api_types_runs_the_backend_generator(calls):
    runner.invoke(cli.app, ["generate", "api-types"])
    assert commands(calls) == ["uv run python -m personascore.general.backend.api.typescript"]


@pytest.mark.component
def test_db_reset_does_nothing_without_yes(calls):
    result = runner.invoke(cli.app, ["db", "reset"])
    assert result.exit_code == 1
    assert "--yes" in result.output
    assert calls == []


@pytest.mark.component
def test_db_reset_refuses_a_database_that_is_not_personascores(monkeypatch, calls):
    monkeypatch.setenv("MONGODB_DB", "unrelated_dev")
    result = runner.invoke(cli.app, ["db", "reset", "--yes"])
    assert result.exit_code == 1
    assert "only databases named personascore_*" in result.output
    assert calls == []


@pytest.mark.component
def test_db_reset_with_yes_runs_the_apps_reset_module(calls):
    result = runner.invoke(cli.app, ["db", "reset", "--yes"])
    assert result.exit_code == 0, result.output
    assert commands(calls) == ["uv run python -m personascore.general.backend.store.reset"]


@pytest.mark.component
def test_env_shows_the_database_and_ports(calls):
    result = runner.invoke(cli.app, ["env"])
    assert result.exit_code == 0
    assert "filesystem" in result.output
    assert ".local/data" in result.output
    assert "8470" in result.output
    assert "5470" in result.output


@pytest.mark.component
def test_development_dependencies_go_into_the_correct_lockfile(calls):
    """A web analysis dependency goes into the frontend's dev dependencies."""
    result = runner.invoke(cli.app, ["deps", "add", "knip", "--part", "frontend", "--dev"])
    assert result.exit_code == 0, result.output
    assert commands(calls) == ["pnpm add --save-dev knip"]


@pytest.mark.component
def test_dev_serves_the_web_app_on_the_port_it_is_given(calls, monkeypatch):
    """A launcher such as Claude's preview picks a free web port and passes it with --port (.claude/launch.json)."""
    started = []
    monkeypatch.setattr(cli.dev, "port_free", lambda _: True)
    monkeypatch.setattr(cli.dev, "run_foreground", lambda ports=None: started.append(ports) or 0)
    result = runner.invoke(cli.app, ["dev", "--port", "5611"])
    assert result.exit_code == 0, result.output
    assert started[0].web == 5611
    assert "http://localhost:5611" in result.output


@pytest.mark.component
def test_dev_refuses_a_port_in_the_background(calls):
    """`pscore status` and `stop` work from the configured ports, so a detached server must run on them."""
    result = runner.invoke(cli.app, ["dev", "--port", "5611", "--detach"])
    assert result.exit_code != 0
    assert "--port" in result.output


@pytest.mark.component
def test_env_reports_selected_sqlite_path(calls, monkeypatch):
    monkeypatch.setenv("DATA_BACKEND", "sqlite")
    monkeypatch.setenv("SQLITE_PATH", "study.sqlite3")
    result = runner.invoke(cli.app, ["env"])
    assert "sqlite" in result.output
    assert "study.sqlite3" in result.output
    assert "MONGODB_DB" not in result.output
