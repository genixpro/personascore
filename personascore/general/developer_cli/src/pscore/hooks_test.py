"""Exercise the installed commit policy through Git in an isolated repository."""

import subprocess

import pytest

from pscore import hooks

pytestmark = [pytest.mark.component, pytest.mark.subprocess]


def test_commits_require_a_body(tmp_path):
    """A trailer cannot stand in for the reason, and a real body passes."""

    def git(*args):
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )

    assert git("init").returncode == 0
    hooks.install(tmp_path)
    assert git("commit", "--allow-empty", "-m", "Change", "-m", "Co-Authored-By: Test").returncode != 0
    result = git("commit", "--allow-empty", "-m", "Change", "-m", "Explain the workflow.")
    assert result.returncode == 0, result.stderr


def test_source_archive_inside_another_checkout_preserves_the_outer_repository(tmp_path):
    """Installing an extracted release must never install hooks into its enclosing checkout."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    archive = tmp_path / "release"
    archive.mkdir()
    hooks.install(archive)
    assert not (tmp_path / ".git/hooks/commit-msg").exists()
