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
import sys
import uuid
from io import StringIO
from pathlib import Path

import typer
from dotenv import dotenv_values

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
    "RECORD_STORE_BACKEND": "filesystem",
    "MONGODB_URI": "mongodb://localhost:27017",
    "MONGODB_DB": "personascore_dev",
    "AUTH_DEV_USER": "dev@example.com",
    "PSCORE_API_PORT": "8470",
    "PSCORE_WEB_PORT": "5470",
}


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
    """Use the same dotenv syntax as the application settings loader."""
    return {key: value for key, value in dotenv_values(stream=StringIO(text)).items() if value is not None}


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
    if path.exists() and "RECORD_STORE_BACKEND" in missing:
        missing["RECORD_STORE_BACKEND"] = "mongodb"
    if missing:
        head = "" if path.exists() else "# Local settings for this checkout. Not committed. See .env.example.\n"
        body = path.read_text(encoding="utf-8") if path.exists() else ""
        # Keep what is there and append, so comments and ordering the developer added survive.
        sep = "" if not body or body.endswith("\n") else "\n"
        path.write_text(head + body + sep + "".join(f"{k}={v}\n" for k, v in missing.items()), encoding="utf-8")
    return {**missing, **current}


def tool_env() -> dict[str, str]:
    """Keep the shell settings and let each project command select its own environment.

    `.env` is deliberately not merged in. The API and Vite each read the file themselves, and the tests must not
    see it at all (personascore/conftest.py): a developer's AUTH_DEV_USER would otherwise reach every test.
    """
    settings = dict(os.environ)
    if (active := settings.get("VIRTUAL_ENV")) and Path(active).resolve() == Path(sys.prefix).resolve():
        settings.pop("VIRTUAL_ENV")
    return settings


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


def run(cmd: list[str], *, cwd: Path = REPO_ROOT, env: dict[str, str] | None = None, stdout: int | None = None) -> int:
    """Run a tool and return its exit code, inheriting stdout unless a file descriptor is supplied."""
    try:
        return subprocess.run(
            cmd, cwd=cwd, env=env if env is not None else tool_env(), stdout=stdout, check=False
        ).returncode
    except FileNotFoundError as exc:
        if exc.filename == cmd[0]:
            tool = "Node.js (which includes npx)" if cmd[0] == "npx" else cmd[0]
            typer.echo(f"Cannot start {cmd[0]}. Install {tool} and make sure it is on PATH.", err=True)
        else:
            typer.echo(f"Cannot start {cmd[0]}: {exc}", err=True)
        return 127


def config_command(*args: str) -> list[str]:
    """The application resolver, used by installation commands in the developer CLI."""
    return ["uv", "run", "python", "-m", "personascore.general.backend.config_cli", *args]


def config_output(*args: str) -> str:
    """Read a machine-readable result, leaving configuration errors on stderr."""
    result = subprocess.run(
        config_command(*args), cwd=REPO_ROOT, env=tool_env(), stdout=subprocess.PIPE, text=True, check=False
    )
    if result.returncode:
        raise typer.Exit(result.returncode)
    return result.stdout
