"""The `.env` handling and tool lookup: what a fresh checkout gets, and that a developer's values are never changed."""

import json
import sys

import pytest

from pscore import env

pytestmark = pytest.mark.unit


def test_parse_env_reads_pairs_and_skips_comments_and_blanks():
    text = "# a comment\n\nA=1\nB = two words \nC=\"quoted\"\nD='single'\nnot a pair\nE=a=b\n"
    assert env.parse_env(text) == {"A": "1", "B": "two words", "C": "quoted", "D": "single", "E": "a=b"}


def test_ensure_env_creates_the_file_with_every_default(tmp_path):
    path = tmp_path / ".env"
    assert env.ensure_env(path) == env.DEFAULT_ENV
    assert env.read_env(path) == env.DEFAULT_ENV
    assert env.read_env(path)["RECORD_STORE_BACKEND"] == "filesystem"
    assert path.read_text().startswith("#")


def test_ensure_env_keeps_existing_values_and_comments_and_adds_only_what_is_missing(tmp_path):
    path = tmp_path / ".env"
    path.write_text("# mine\nMONGODB_DB=personascore_other\nSECRET=keep")
    settings = env.ensure_env(path)
    assert settings["MONGODB_DB"] == "personascore_other"
    assert settings["RECORD_STORE_BACKEND"] == "mongodb"
    assert settings["SECRET"] == "keep"
    assert settings["PSCORE_API_PORT"] == env.DEFAULT_ENV["PSCORE_API_PORT"]
    text = path.read_text()
    assert text.startswith("# mine\nMONGODB_DB=personascore_other\nSECRET=keep\n")
    assert text.count("MONGODB_DB=") == 1


def test_ensure_env_leaves_a_complete_file_untouched(tmp_path):
    path = tmp_path / ".env"
    env.ensure_env(path)
    before = path.read_text()
    env.ensure_env(path)
    assert path.read_text() == before


def test_pnpm_on_the_path_is_used_directly(monkeypatch):
    monkeypatch.setattr(env.shutil, "which", lambda _: "/usr/bin/pnpm")
    assert env.pnpm() == ["pnpm"]


def test_tool_environment_clears_the_cli_venv_without_losing_other_settings(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "cli" / ".venv"))
    monkeypatch.setenv("VIRTUAL_ENV", "cli/.venv")
    monkeypatch.setenv("PSCORE_CONFIG", "example.toml")
    child = env.tool_env()
    assert "VIRTUAL_ENV" not in child
    assert child["PSCORE_CONFIG"] == "example.toml"
    assert env.os.environ["VIRTUAL_ENV"] == "cli/.venv"


def test_run_reports_missing_dependencies_without_raising(monkeypatch, capsys):
    def missing(*_args, **_kwargs):
        raise FileNotFoundError(2, "No such file or directory", "npx")

    monkeypatch.setattr(env.subprocess, "run", missing)
    assert env.run(["npx", "--yes", "pnpm"]) == 127
    assert "npx" in capsys.readouterr().err


def test_without_pnpm_the_pinned_version_runs_through_npx(monkeypatch, tmp_path):
    monkeypatch.setattr(env.shutil, "which", lambda _: None)
    monkeypatch.setattr(env, "REPO_ROOT", tmp_path)
    (tmp_path / "package.json").write_text(json.dumps({"packageManager": "pnpm@9.9.9+sha512.abc"}))
    assert env.pnpm() == ["npx", "--yes", "pnpm@9.9.9"]


def test_bootstrap_recognizes_dotenv_syntax_used_by_the_app():
    assert env.parse_env("export PSCORE_WEB_PORT=9100 # dev port\n") == {"PSCORE_WEB_PORT": "9100"}


def test_linked_worktrees_receive_distinct_stable_resources(tmp_path):
    """A worktree's database and ports survive restarts without colliding with a sibling."""
    common = tmp_path / ".git"
    first = tmp_path / "one"
    second = tmp_path / "two"
    for path in (first, second):
        gitdir = common / "worktrees" / path.name
        gitdir.mkdir(parents=True)
        (gitdir / "commondir").write_text("../..")
        path.mkdir()
        (path / ".git").write_text(f"gitdir: {gitdir}")
    one = env.worktree_defaults(first)
    two = env.worktree_defaults(second)
    assert one == env.worktree_defaults(first)
    assert one["MONGODB_DB"] != two["MONGODB_DB"]
    assert (
        len(
            {one[key] for key in ("PSCORE_API_PORT", "PSCORE_WEB_PORT")}
            | {two[key] for key in ("PSCORE_API_PORT", "PSCORE_WEB_PORT")}
        )
        == 4
    )
