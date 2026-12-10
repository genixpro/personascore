"""Where things are and how to run them: the repository root, the local `.env`, and the project's tools.

Everything else in pscore goes through here to find a path or start a process, so the commands themselves stay a
list of steps.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import uuid
from pathlib import Path

# <repo>/personascore/general/developer_cli/src/pscore/env.py
REPO_ROOT = Path(__file__).resolve().parents[5]
PACKAGE = REPO_ROOT / "personascore"
CLI_PROJECT = PACKAGE / "general" / "developer_cli"
ENV_FILE = REPO_ROOT / ".env"
LOCAL_DIR = REPO_ROOT / ".local"

# What a fresh checkout's `.env` starts with. Ports sit away from the usual 8000/5173 so the app can run beside
# other projects on the same machine; change them in `.env` if they clash.
DEFAULT_ENV = {
    "DEPLOYMENT_PRESET": "local",
    "DATA_BACKEND": "filesystem",
    "MONGODB_URI": "mongodb://localhost:27017",
    "MONGODB_DB": "personascore_dev",
    "AUTH_DEV_USER": "dev@example.com",
    "PSCORE_API_PORT": "8470",
    "PSCORE_WEB_PORT": "5470",
}
# pscore only ever drops a database whose name starts with this, so a mistyped MONGODB_DB cannot cost real data.
DB_PREFIX = "personascore_"


def worktree_defaults(root: Path) -> dict[str, str]:
    """Allocate persistent, disjoint development resources for linked checkouts of this repository."""
    gitfile = root / ".git"
    if not gitfile.is_file():
        return DEFAULT_ENV.copy()
    # A separate git directory can also use a gitfile. Only linked worktrees have commondir.
    gitdir = root / gitfile.read_text().strip().removeprefix("gitdir: ")
    common = gitdir / "commondir"
    if not common.is_file():
        return DEFAULT_ENV.copy()
    registry = (gitdir / common.read_text().strip()).resolve() / "pscore-worktrees.sqlite"
    with sqlite3.connect(registry, timeout=15) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS worktrees (id INTEGER PRIMARY KEY, path TEXT UNIQUE, database_name TEXT)")
        db.execute(
            "INSERT OR IGNORE INTO worktrees(path, database_name) VALUES (?, ?)",
            (str(gitdir.resolve()), "personascore_wt_" + uuid.uuid4().hex),
        )
        number, database = db.execute(
            "SELECT id, database_name FROM worktrees WHERE path=?", (str(gitdir.resolve()),)
        ).fetchone()
    port = 12000 + 2 * number
    if port >= 65535:
        raise ValueError("The worktree port range is exhausted.")
    return {**DEFAULT_ENV, "MONGODB_DB": database, "PSCORE_API_PORT": str(port), "PSCORE_WEB_PORT": str(port + 1)}


def parse_env(text: str) -> dict[str, str]:
    """The KEY=VALUE pairs of a `.env` file. Blank lines and `#` comments are skipped; quotes around a value go."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        # A value wrapped in matching quotes is the text between them, as dotenv readers treat it.
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key.strip()] = value
    return out


def read_env(path: Path | None = None) -> dict[str, str]:
    """The settings in `.env`, or none if the file does not exist yet."""
    path = path or ENV_FILE
    return parse_env(path.read_text(encoding="utf-8")) if path.exists() else {}


def ensure_env(path: Path | None = None) -> dict[str, str]:
    """Create `.env` with local defaults if it is missing, and add any default a later version introduced.

    Existing values are never changed: the file is the developer's. Returns the settings now in the file.
    """
    path = path or ENV_FILE
    current = read_env(path)
    missing = {k: v for k, v in worktree_defaults(path.parent).items() if k not in current}
    if path.exists():
        missing.pop("DEPLOYMENT_PRESET", None)
    if path.exists() and "DATA_BACKEND" in missing:
        missing["DATA_BACKEND"] = "mongodb"
    if missing:
        head = "" if path.exists() else "# Local settings for this checkout. Not committed. See .env.example.\n"
        body = path.read_text(encoding="utf-8") if path.exists() else ""
        # Keep what is there and append, so comments and ordering the developer added survive.
        sep = "" if not body or body.endswith("\n") else "\n"
        path.write_text(head + body + sep + "".join(f"{k}={v}\n" for k, v in missing.items()), encoding="utf-8")
    return {**missing, **current}


def setting(name: str) -> str:
    """One setting: the process environment first, then `.env`, then the local default."""
    return os.environ.get(name) or read_env().get(name) or worktree_defaults(ENV_FILE.parent)[name]


def data_backend() -> str:
    """Read the backend selection without importing application dependencies into the developer CLI."""
    settings = read_env() | dict(os.environ)
    return settings.get("DATA_BACKEND") or (
        "mongodb"
        if {"MONGODB_DB", "MONGODB_URI"} & settings.keys() or settings.get("ENV", "local") != "local"
        else "filesystem"
    )


def tool_env() -> dict[str, str]:
    """The environment the project's tools run in: this process's, unchanged.

    `.env` is deliberately not merged in. The API and Vite each read the file themselves, and the tests must not
    see it at all (personascore/conftest.py): a developer's AUTH_DEV_USER would otherwise reach every test.
    """
    return dict(os.environ)


def pnpm() -> list[str]:
    """The command that runs the pinned pnpm: the one on PATH, else the pinned version through npx.

    package.json's `packageManager` pins the version. A machine without pnpm still has npx (it ships with Node),
    which downloads that exact version once and caches it.
    """
    if shutil.which("pnpm"):
        return ["pnpm"]
    pinned = "pnpm"
    manifest = REPO_ROOT / "package.json"
    if manifest.exists():
        spec = str(json.loads(manifest.read_text(encoding="utf-8")).get("packageManager", ""))
        # The pin may carry a hash after "+" (as Corepack writes it); npx wants only name@version.
        if spec.startswith("pnpm@"):
            pinned = spec.split("+", maxsplit=1)[0]
    return ["npx", "--yes", pinned]


def run(cmd: list[str], *, cwd: Path = REPO_ROOT, env: dict[str, str] | None = None) -> int:
    """Run a tool in the foreground, with its output going straight to the terminal. Returns its exit code."""
    return subprocess.run(cmd, cwd=cwd, env=env or tool_env(), check=False).returncode
