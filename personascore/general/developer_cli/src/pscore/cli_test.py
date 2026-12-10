"""The commands as a developer types them, with the tools they start replaced by a recorder."""

import shutil
import subprocess

import pytest
from typer.testing import CliRunner

from pscore import cli, env

runner = CliRunner()


@pytest.mark.component
def test_root_help_guides_hosted_and_local_users():
    result = runner.invoke(cli.app, ["--help"], terminal_width=100)
    assert result.exit_code == 0, result.output
    assert "pscore login" in result.output
    assert "pscore install" in result.output
    assert "pscore COMMAND --help" in result.output
    assert "Local installation" in result.output
    assert "Repository development" in result.output


@pytest.mark.component
@pytest.mark.subprocess
def test_checkout_launcher_explains_missing_uv(tmp_path):
    result = subprocess.run(
        [str(env.REPO_ROOT / "pscore"), "--help"],
        env={"PATH": str(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 127
    assert "Install uv" in result.stderr
    assert "./pscore --help" in result.stderr


@pytest.fixture
def calls(monkeypatch, tmp_path):
    """Every tool a command starts, as (command, folder), with all of them succeeding."""
    seen: list[tuple[list[str], str]] = []

    def fake_run(cmd, *, cwd=env.REPO_ROOT, env=None):
        seen.append((cmd, cwd.name))
        return 0

    monkeypatch.setattr(env, "run", fake_run)
    monkeypatch.setattr(env, "config_output", lambda *_: "[8470, 5470]")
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
@pytest.mark.parametrize("command", ["show", "validate"])
def test_config_role_typo_is_caught_before_starting_the_backend(calls, command):
    result = runner.invoke(cli.app, ["config", command, "--role", "workers"])
    assert result.exit_code == 2
    assert "--role" in result.output
    assert "worker" in result.output
    assert not calls


@pytest.mark.component
def test_unknown_home_in_config_path_names_the_option(calls):
    result = runner.invoke(cli.app, ["--config", "~pscore-no-such-test-user/settings.toml", "config", "show"])
    assert result.exit_code == 2
    assert "--config" in result.output
    assert "home directory" in result.output
    assert not calls


@pytest.mark.component
def test_database_help_exposes_fresh_bootstrap_tools_only(calls):
    result = runner.invoke(cli.app, ["db", "--help"])
    assert result.exit_code == 0, result.output
    assert "reset" in result.output
    assert "backfill-sids" not in result.output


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
def test_cli_suite_accepts_a_checkout_relative_path(calls, monkeypatch):
    monkeypatch.chdir(env.REPO_ROOT)
    path = env.CLI_PROJECT / "src/pscore/dev_test.py"
    result = runner.invoke(cli.app, ["test", "--part", "cli", str(path.relative_to(env.REPO_ROOT))])
    assert result.exit_code == 0, result.output
    assert calls[0][0][-1] == str(path)


@pytest.mark.component
@pytest.mark.parametrize("profile", [[], ["--profile", "edit"]])
@pytest.mark.parametrize("expression", ["misspelled", "unit and"])
def test_invalid_test_tags_name_the_option_before_selecting_suites(calls, monkeypatch, profile, expression):
    monkeypatch.setattr(cli.gates, "changed", lambda _: [])
    result = runner.invoke(cli.app, ["test", "--part", "cli", *profile, "--tags", expression])
    assert result.exit_code == 2, result.output
    assert "--tags" in result.output
    assert calls == []


@pytest.mark.component
def test_invalid_test_profile_names_the_option_and_choices(calls):
    result = runner.invoke(cli.app, ["test", "--profile", "missing"])
    assert result.exit_code == 2
    assert "--profile" in result.output
    assert "commit" in result.output


@pytest.mark.component
def test_test_profile_reports_an_empty_selection(calls, monkeypatch):
    monkeypatch.setattr(cli.gates, "changed", lambda _: [])
    result = runner.invoke(cli.app, ["test", "--profile", "edit"])
    assert result.exit_code == 0
    assert "No tests selected" in result.output
    assert calls == []


@pytest.mark.component
@pytest.mark.parametrize("group", ["ui", "analyze", "design", "evals"])
def test_bare_developer_groups_show_their_commands(calls, group):
    result = runner.invoke(cli.app, [group])
    assert "Commands" in result.output


@pytest.mark.component
def test_eval_compare_finds_the_bundled_baseline_from_another_directory(tmp_path, monkeypatch):
    candidate = tmp_path / "candidate.json"
    shutil.copyfile(env.REPO_ROOT / "spikes/phase2/results/shape_reliability.json", candidate)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(cli.app, ["evals", "compare", candidate.name])
    assert result.exit_code == 0, result.output
    assert "Statements with their own citations" in result.output


@pytest.mark.component
def test_eval_compare_names_the_file_with_invalid_results(tmp_path):
    candidate = tmp_path / "candidate.json"
    candidate.write_text('{"unexpected": true}')
    result = runner.invoke(cli.app, ["evals", "compare", str(candidate)])
    assert result.exit_code == 2, result.output
    assert candidate.name in result.output
    assert "JSON array" in result.output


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
    monkeypatch.setattr(cli.public_api, "check", lambda: 0)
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
@pytest.mark.parametrize("flags", [[], ["--yes"]])
def test_db_reset_delegates_preview_and_confirmation_to_the_app(calls, flags):
    result = runner.invoke(cli.app, ["db", "reset", *flags])
    assert result.exit_code == 0, result.output
    assert commands(calls) == [" ".join(["uv run python -m personascore.general.backend.store.reset", *flags])]


@pytest.mark.component
def test_env_uses_the_app_resolver_for_the_installation(calls, monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_PRESET", "gcp")
    result = runner.invoke(cli.app, ["env"])
    assert result.exit_code == 0, result.output
    assert commands(calls) == ["uv run python -m personascore.general.backend.config_cli env"]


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
    assert not env.ENV_FILE.exists()


@pytest.mark.component
def test_dev_reports_an_occupied_port_before_starting(calls, monkeypatch):
    monkeypatch.setattr(cli.dev, "port_free", lambda port: port != 5470)
    monkeypatch.setattr(cli.dev, "start_watchdog", lambda: pytest.fail("Dev started with an occupied port"))
    result = runner.invoke(cli.app, ["dev"])
    assert result.exit_code == 1
    assert "5470" in result.output
    assert "already in use" in result.output
    assert calls == []


@pytest.mark.component
def test_config_choices_reach_the_resolver(calls, monkeypatch, tmp_path):
    monkeypatch.delenv("PSCORE_CONFIG", raising=False)
    monkeypatch.delenv("PSCORE_OVERRIDES", raising=False)
    path = tmp_path / "installation.toml"
    result = runner.invoke(
        cli.app,
        ["--config", str(path), "--set", "records.record_store_backend=sqlite", "config", "validate", "--role", "worker"],
    )
    assert result.exit_code == 0, result.output
    assert env.tool_env()["PSCORE_CONFIG"] == str(path.resolve())
    assert env.tool_env()["PSCORE_OVERRIDES"] == "records.record_store_backend=sqlite"
    assert commands(calls) == ["uv run python -m personascore.general.backend.config_cli validate --role worker"]
