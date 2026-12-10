"""Exercise the public Bash installer in an isolated home without network access."""

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = [pytest.mark.component, pytest.mark.subprocess]

INSTALLER = Path(__file__).with_name("install.sh")


def invoke(home, path):
    return subprocess.run(
        ["bash", str(INSTALLER)], env={"HOME": str(home), "PATH": path}, capture_output=True, text=True, check=False
    )


def test_preserves_existing_command(tmp_path):
    command = tmp_path / ".local/bin/pscore"
    command.parent.mkdir(parents=True)
    command.write_text("existing command")
    result = invoke(tmp_path, os.environ["PATH"])
    assert result.returncode != 0
    assert "already exists" in result.stderr
    assert command.read_text() == "existing command"


def test_corrupt_download_can_be_retried(tmp_path):
    curl = tmp_path / "curl"
    curl.write_text('#!/bin/sh\nprintf incomplete > "$4"\n')
    curl.chmod(0o755)
    for _ in range(2):
        result = invoke(tmp_path, f"{tmp_path}:{os.environ['PATH']}")
        assert result.returncode != 0
        assert "Checksum mismatch" in result.stderr
        assert not (tmp_path / ".local/bin/pscore").exists()
