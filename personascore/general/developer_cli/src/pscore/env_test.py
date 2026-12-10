"""The `.env` handling and tool lookup: what a fresh checkout gets, and that a developer's values are never changed."""

import json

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
    assert env.read_env(path)["DATA_BACKEND"] == "filesystem"
    assert path.read_text().startswith("#")


def test_ensure_env_keeps_existing_values_and_comments_and_adds_only_what_is_missing(tmp_path):
    path = tmp_path / ".env"
    path.write_text("# mine\nMONGODB_DB=personascore_other\nSECRET=keep")
    settings = env.ensure_env(path)
    assert settings["MONGODB_DB"] == "personascore_other"
    assert settings["DATA_BACKEND"] == "mongodb"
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


def test_the_default_database_is_one_pscore_may_reset():
    assert env.DEFAULT_ENV["MONGODB_DB"].startswith(env.DB_PREFIX)


def test_pnpm_on_the_path_is_used_directly(monkeypatch):
    monkeypatch.setattr(env.shutil, "which", lambda _: "/usr/bin/pnpm")
    assert env.pnpm() == ["pnpm"]


def test_without_pnpm_the_pinned_version_runs_through_npx(monkeypatch, tmp_path):
    monkeypatch.setattr(env.shutil, "which", lambda _: None)
    monkeypatch.setattr(env, "REPO_ROOT", tmp_path)
    (tmp_path / "package.json").write_text(json.dumps({"packageManager": "pnpm@9.9.9+sha512.abc"}))
    assert env.pnpm() == ["npx", "--yes", "pnpm@9.9.9"]


def test_the_environment_wins_over_the_file_which_wins_over_the_default(monkeypatch, tmp_path):
    path = tmp_path / ".env"
    path.write_text("PSCORE_API_PORT=9001\n")
    monkeypatch.setattr(env, "ENV_FILE", path)
    monkeypatch.delenv("PSCORE_API_PORT", raising=False)
    monkeypatch.delenv("PSCORE_WEB_PORT", raising=False)
    assert env.setting("PSCORE_API_PORT") == "9001"
    assert env.setting("PSCORE_WEB_PORT") == env.DEFAULT_ENV["PSCORE_WEB_PORT"]
    monkeypatch.setenv("PSCORE_API_PORT", "9002")
    assert env.setting("PSCORE_API_PORT") == "9002"
    assert env.tool_env()["PSCORE_API_PORT"] == "9002"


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
