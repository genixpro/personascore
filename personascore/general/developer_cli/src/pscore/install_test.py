"""Exercise the public Bash installer in an isolated home without network access."""

import os
import re
import shutil
import subprocess
import tarfile
from hashlib import sha256
from pathlib import Path

import pytest

pytestmark = [pytest.mark.component, pytest.mark.subprocess]

INSTALLER = Path(__file__).with_name("install.sh")


def invoke(home, path, installer=INSTALLER):
    return subprocess.run(
        ["bash", str(installer)], env={"HOME": str(home), "PATH": path}, capture_output=True, text=True, check=False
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


@pytest.fixture
def staged_release(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    archive_source = tmp_path / "release"
    archive_source.mkdir()
    launcher = archive_source / "pscore"
    launcher.write_text("#!/bin/sh\nprintf 'New release\\n'\n")
    launcher.chmod(0o755)
    archive = tmp_path / "release.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        bundle.add(archive_source, arcname="release")
    installer = tmp_path / "install.sh"
    installer.write_text(
        re.sub(
            r'(?<=source.tar.gz" )[a-f0-9]{64}',
            sha256(archive.read_bytes()).hexdigest(),
            INSTALLER.read_text(),
            count=1,
        )
    )
    curl = tools / "curl"
    curl.write_text(f'#!/bin/sh\nfor destination do :; done\ncp "{archive}" "$destination"\n')
    curl.chmod(0o755)
    uv = tools / "uv"
    uv.write_text("#!/bin/sh\nexit 0\n")
    uv.chmod(0o755)
    return installer, f"{tools}:{os.environ['PATH']}", archive


def test_install_retries_and_upgrades_an_existing_hosted_cli(tmp_path, staged_release):
    installer, path, archive = staged_release
    home = tmp_path / "home"
    root = home / ".local/share/personascore"
    source = root / "source"
    source.mkdir(parents=True)
    previous = "a" * 40
    (source / ".installed-revision").write_text(previous + "\n")
    (source / "existing-file").write_text("keep me")
    bin_dir = home / ".local/bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "pscore").symlink_to(root / "launch")
    contexts = home / ".config/personascore/contexts.json"
    contexts.parent.mkdir(parents=True)
    contexts.write_text("test preferences")

    result = invoke(home, path, installer)
    assert result.returncode == 0, result.stderr
    assert "Previous release saved" in result.stdout
    assert (root / f"source.backup-{previous}" / "existing-file").read_text() == "keep me"
    launch = subprocess.run(
        [str(bin_dir / "pscore"), "--help"],
        env={"HOME": str(home), "PATH": path},
        capture_output=True,
        text=True,
        check=True,
    )
    assert "New release" in launch.stdout
    assert contexts.read_text() == "test preferences"

    archive.unlink()
    assert invoke(home, path, installer).returncode == 0


def test_failed_upgrade_preserves_previous_release(tmp_path, staged_release):
    installer, path, archive = staged_release
    home = tmp_path / "home"
    source = home / ".local/share/personascore/source"
    source.mkdir(parents=True)
    old_marker = source / ".installed-revision"
    old_marker.write_text("a" * 40 + "\n")
    archive.write_bytes(b"failed download")
    result = invoke(home, path, installer)
    assert result.returncode != 0
    assert "Checksum mismatch" in result.stderr
    assert old_marker.read_text() == "a" * 40 + "\n"
    assert not (source.parent / "install.lock").exists()


def test_upgrade_explains_how_to_preserve_local_installation(tmp_path, staged_release):
    installer, path, _archive = staged_release
    home = tmp_path / "home"
    source = home / ".local/share/personascore/source"
    source.mkdir(parents=True)
    (source / ".installed-revision").write_text("a" * 40 + "\n")
    (source / "personascore.toml").write_text("# local configuration\n")
    result = invoke(home, path, installer)
    assert result.returncode != 0
    assert "local app" in result.stderr
    assert "Move" in result.stderr
    assert (source / "personascore.toml").is_file()


def test_installer_explains_a_missing_system_dependency(tmp_path):
    bash = shutil.which("bash")
    assert bash is not None
    (tmp_path / "bash").symlink_to(bash)
    result = invoke(tmp_path / "home", str(tmp_path))
    assert result.returncode != 0
    assert "Install curl" in result.stderr
    assert "run the installer again" in result.stderr


def test_installer_preserves_a_conflicting_launcher_directory(tmp_path, staged_release):
    installer, path, _archive = staged_release
    home = tmp_path / "home"
    launcher = home / ".local/share/personascore/launch"
    launcher.mkdir(parents=True)
    (launcher / "keep").write_text("existing data")
    result = invoke(home, path, installer)
    assert result.returncode != 0
    assert "launcher path" in result.stderr
    assert sorted(item.name for item in launcher.iterdir()) == ["keep"]
    assert not (home / ".local/bin/pscore").exists()


def test_smoke_check_failure_restores_previous_release(tmp_path, staged_release):
    installer, path, archive = staged_release
    home = tmp_path / "home"
    source = home / ".local/share/personascore/source"
    source.mkdir(parents=True)
    old_marker = source / ".installed-revision"
    old_marker.write_text("a" * 40 + "\n")
    (source / "existing-file").write_text("keep me")
    release = tmp_path / "release"
    (release / "pscore").write_text("#!/bin/sh\nexit 1\n")
    with tarfile.open(archive, "w:gz") as bundle:
        bundle.add(release, arcname="release")
    installer.write_text(
        re.sub(
            r'(?<=source.tar.gz" )[a-f0-9]{64}',
            sha256(archive.read_bytes()).hexdigest(),
            installer.read_text(),
            count=1,
        )
    )
    result = invoke(home, path, installer)
    assert result.returncode != 0
    assert "Could not start Persona Score" in result.stderr
    assert old_marker.read_text() == "a" * 40 + "\n"
    assert (source / "existing-file").read_text() == "keep me"
    assert not (source.parent / "install.lock").exists()
