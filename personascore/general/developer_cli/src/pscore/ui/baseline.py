"""The last version of the web app, built beside the working tree, so the browser gate compares the two.

The gate used to compare each screen with reference images kept in the repository. Those only matched on the machine
that recorded them, so each platform kept its own set, and every intended change meant recording both again (user
decision, 2026-12-09, to replace them). Now both versions are captured on the same machine in the same run: fonts,
Chromium and rendering are identical on each side, and nothing has to be recorded or committed.
"""

import hashlib
import io
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from pscore import env

# The inputs, besides the version itself, that decide what a capture of it looks like: the browser driver with its
# scenes and fixture data, and the locked Python packages, which pin Playwright and so Chromium.
CAPTURE_INPUTS = (Path(__file__).parent, Path("uv.lock"))
# Captures of past versions kept in .local/ui-captures, newest first; older ones are removed.
KEEP = 6
DEPENDENCIES = ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml")


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)


def _commit(root: Path, rev: str) -> str | None:
    """The full commit id `rev` names, or None when it names none."""
    found = _git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    return found.stdout.strip() if found.returncode == 0 else None


def last_version(root: Path, explicit: str | None = None) -> str | None:
    """The commit to compare with: `explicit` when given, else where this work leaves trunk.

    That is the merge base of HEAD and origin/main, so a branch is compared with the trunk it started from and
    uncommitted work with what it changes. On trunk itself with nothing uncommitted (CI after a push to main), the
    merge base is HEAD, so the last version is HEAD's parent. None when there is nothing to compare with.
    """
    if explicit:
        return _commit(root, explicit)
    merged = _git(root, "merge-base", "origin/main", "HEAD")
    base = merged.stdout.strip() if merged.returncode == 0 else _commit(root, "HEAD")
    if base and base == _commit(root, "HEAD") and not _git(root, "status", "--porcelain").stdout.strip():
        return _commit(root, "HEAD^")
    return base


def describe(root: Path, commit: str) -> str:
    """The commit's short id and subject, as reports name the version compared with."""
    return _git(root, "log", "-1", "--format=%h %s", commit).stdout.strip() or commit[:12]


def capture_key(root: Path, commit: str) -> str:
    """Names the captures of `commit`: they are reused while the driver, its fixtures and the browser are unchanged."""
    digest = hashlib.sha256(f"{commit} {sys.platform}".encode())
    for item in CAPTURE_INPUTS:
        path = item if item.is_absolute() else root / item
        if path.is_dir():
            files = sorted(p for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
        else:
            files = [path] if path.is_file() else []
        for file in files:
            if not file.name.endswith("_test.py"):
                digest.update(file.relative_to(path.parent).as_posix().encode())
                digest.update(file.read_bytes())
    return f"{commit[:12]}-{digest.hexdigest()[:12]}"


def captures_dir(root: Path, key: str) -> Path:
    """Where the captures of one version live, removing all but the newest few others."""
    folder = root / ".local/ui-captures"
    folder.mkdir(parents=True, exist_ok=True)
    others = sorted((p for p in folder.iterdir() if p.is_dir() and p.name != key), key=lambda p: p.stat().st_mtime)
    for old in others[: max(0, len(others) - (KEEP - 1))]:
        shutil.rmtree(old, ignore_errors=True)
    return folder / key


def build(root: Path, commit: str, out: Path) -> int:
    """Build the web app as it was at `commit` into `out`, from an export of that commit outside the checkout.

    The working tree's installed packages are reused when the commit's dependency files match them; otherwise the
    export installs its own from its lockfile.
    """
    source = out.parent / f"{out.name}-source"
    source.mkdir(parents=True)
    archive = subprocess.run(["git", "archive", "--format=tar", commit], cwd=root, capture_output=True, check=False)
    if archive.returncode:
        print(archive.stderr.decode(), file=sys.stderr)
        return archive.returncode
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(source, filter="data")
    same = _git(root, "diff", "--quiet", commit, "--", *DEPENDENCIES).returncode == 0
    if same and (root / "node_modules").is_dir():
        (source / "node_modules").symlink_to(root / "node_modules", target_is_directory=True)
    else:
        status = env.run([*env.pnpm(), "install", "--frozen-lockfile"], cwd=source)
        if status:
            return status
    return env.run(
        [
            *env.pnpm(),
            "exec",
            "vite",
            "build",
            "--config",
            "personascore/general/frontend/vite.config.ts",
            "--outDir",
            str(out),
        ],
        cwd=source,
    )
