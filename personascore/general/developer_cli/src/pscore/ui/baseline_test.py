"""The browser gate compares with the version this work starts from, in a real Git repository."""

import subprocess

import pytest

from pscore.ui import baseline

pytestmark = [pytest.mark.component, pytest.mark.subprocess]


@pytest.fixture
def repo(tmp_path):
    """A trunk of two commits, with origin/main at the second, as a fresh clone of main has."""

    def git(*args):
        result = subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()

    git("init", "-q", "-b", "main")
    for n in (1, 2):
        (tmp_path / "screen.txt").write_text(f"version {n}\n")
        git("add", ".")
        git("commit", "-q", "-m", f"Version {n}")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    return tmp_path, git


def test_trunk_with_nothing_uncommitted_compares_with_the_parent(repo):
    """CI after a push to main: the last version is the commit before this one."""
    root, git = repo
    assert baseline.last_version(root) == git("rev-parse", "HEAD^")


def test_uncommitted_work_compares_with_what_it_changes(repo):
    root, git = repo
    (root / "screen.txt").write_text("version 3\n")
    assert baseline.last_version(root) == git("rev-parse", "HEAD")


def test_a_branch_compares_with_the_trunk_it_left(repo):
    """Commits not yet on origin/main are part of the work, so the comparison starts where they leave trunk."""
    root, git = repo
    trunk = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "Local work")
    assert baseline.last_version(root) == trunk


def test_a_named_version_wins_and_an_unknown_one_is_none(repo):
    root, git = repo
    assert baseline.last_version(root, "HEAD") == git("rev-parse", "HEAD")
    assert baseline.last_version(root, "no-such-version") is None


def test_captures_are_kept_by_version(repo):
    """Each commit has its own captures; a later run of the same version reuses them."""
    root, git = repo
    head, parent = git("rev-parse", "HEAD"), git("rev-parse", "HEAD^")
    assert baseline.capture_key(root, head) == baseline.capture_key(root, head)
    assert baseline.capture_key(root, head) != baseline.capture_key(root, parent)
