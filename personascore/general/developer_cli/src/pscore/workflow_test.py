"""Developer report commands keep machine-readable output on stdout."""

import json
import subprocess
import sys

import pytest


@pytest.mark.component
@pytest.mark.subprocess
def test_measured_coverage_prints_check_progress_on_stderr(tmp_path):
    (tmp_path / "coverage.json").write_text('{"general/backend": {"covered": 3, "lines": 4}}')
    check = tmp_path / "pscore"
    check.write_text("#!/bin/sh\nprintf 'Running the checks\\n'\n")
    check.chmod(0o700)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from pathlib import Path; import sys; from pscore.cli import app; from pscore import env; "
            "env.REPO_ROOT = env.LOCAL_DIR = Path(sys.argv.pop(1)); app()",
            str(tmp_path),
            "analyze",
            "coverage",
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["rows"][0]["covered"] == 3
    assert "Running the checks" in result.stderr
