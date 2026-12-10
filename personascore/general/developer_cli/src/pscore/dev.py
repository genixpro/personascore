"""The local dev servers: the API (uvicorn, reloading) and the web app (Vite), started and stopped together.

`pscore dev` runs both in the terminal until Ctrl-C. `pscore dev --detach` starts them in the background, writes
their process ids to `.local/dev.json` and their output to `.local/logs/`, and returns once both answer;
`pscore stop` ends them and `pscore status` says whether they are up.

They run on the ports `.env` names, which differ for every worktree (env.worktree_defaults). A launcher that hands
out ports itself, such as Claude's preview pane reading the shared `.claude/launch.json`, passes the web port with
`pscore dev --port`; the API then keeps its own port while it is free, so several checkouts' servers run side by
side from one committed launch file.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pscore import env

STATE_FILE = env.LOCAL_DIR / "dev.json"
LOG_DIR = env.LOCAL_DIR / "logs"
READY_SECONDS = 90
API_APP = "personascore.general.backend.api.app:app"


@dataclass(frozen=True)
class Ports:
    """The two dev servers' ports: the API's, and the web app's, which proxies `/api` to the API."""

    api: int
    web: int

    def environment(self) -> dict[str, str]:
        """Give both runtimes the exact pair chosen by the launcher."""
        prior = os.environ.get("PSCORE_OVERRIDES", "")
        return {
            "PSCORE_API_PORT": str(self.api),
            "PSCORE_WEB_PORT": str(self.web),
            "PSCORE_LAUNCHED": "1",
            "PSCORE_OVERRIDES": f"{prior}\nweb.pscore_api_port={self.api}\nweb.pscore_web_port={self.web}".lstrip("\n"),
        }


@dataclass(frozen=True)
class Server:
    """One dev server: its name, the command that starts it, the URL that answers once it is up, and its environment."""

    name: str
    cmd: list[str]
    url: str
    env: dict[str, str] = field(default_factory=dict)


def configured_ports() -> Ports:
    """Resolve ports alongside the rest of the application's settings."""
    api, web = json.loads(env.config_output("ports"))
    return Ports(api=api, web=web)


def port_free(port: int) -> bool:
    """Whether a server could listen on this local port now. uvicorn and Vite both listen on the loopback address."""
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def free_port() -> int:
    """A local port no server is listening on, chosen by the operating system."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def choose_ports(
    web: int | None, *, is_free: Callable[[int], bool] = port_free, spare: Callable[[], int] = free_port
) -> Ports:
    """The ports to run on: the configured pair, or the web port a launcher chose with the API's beside it.

    The launcher only finds the web port free, so the API keeps its configured port only while that is free too
    and is not the web port; otherwise it takes a spare one. Either way the pair cannot collide with each other.
    """
    configured = configured_ports()
    if web is None:
        return configured
    api = configured.api if configured.api != web and is_free(configured.api) else spare()
    return Ports(api=api, web=web)


def servers(ports: Ports | None = None) -> list[Server]:
    """The two dev servers, on the given ports or else the ones `.env` names.

    Both get the same pair, including a command-specific port chosen for a foreground preview.
    """
    ports = ports or configured_ports()
    api, web = str(ports.api), str(ports.web)
    overrides = ports.environment()
    return [
        Server(
            "api",
            # Reload on a change to the app's Python only: the default would also restart for the CLI and the venv.
            ["uv", "run", "uvicorn", API_APP, "--reload", "--reload-dir", "personascore", "--port", api],
            f"http://127.0.0.1:{api}/api/health",
            overrides,
        ),
        # strictPort: fail if the port is taken instead of moving to the next one, where the browser would not look.
        Server("web", [*env.pnpm(), "run", "dev", "--strictPort"], f"http://localhost:{web}/", overrides),
    ]


def answers(url: str) -> bool:
    """Whether a server answers at this URL. Any HTTP reply counts: the question is only whether it is up."""
    try:
        with urllib.request.urlopen(url, timeout=2):  # noqa: S310 -- a fixed local http URL built above
            return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, OSError):
        return False


def alive(pid: int) -> bool:
    """Whether a process with this id exists."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_state(path: Path | None = None) -> dict[str, int]:
    """The process ids of the detached servers by name, or none if nothing was started in the background."""
    path = path or STATE_FILE
    if not path.exists():
        return {}
    try:
        return {str(k): int(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}
    except (ValueError, AttributeError):
        # A half-written or hand-edited file is the same as no file: nothing we can stop by id.
        return {}


def _stop_group(pid: int) -> None:
    """End a server and everything it started (uvicorn's reloader and Vite both run children)."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGTERM)


def stop(path: Path | None = None) -> list[str]:
    """Stop the detached servers. Returns the names of those that were running."""
    path = path or STATE_FILE
    state = read_state(path)
    stopped = [name for name, pid in state.items() if alive(pid)]
    for pid in state.values():
        _stop_group(pid)
    path.unlink(missing_ok=True)
    return stopped


def wait_ready(
    started: dict[str, subprocess.Popen[bytes]], launched: list[Server], seconds: int = READY_SECONDS
) -> list[str]:
    """Wait until every server answers. Returns the names that did not: exited early, or still silent at the end."""
    pending = {s.name: s.url for s in launched if s.name in started}
    deadline = time.monotonic() + seconds
    while pending and time.monotonic() < deadline:
        for name, url in list(pending.items()):
            if answers(url):
                del pending[name]
            elif started[name].poll() is not None:
                # It exited before answering; waiting longer cannot help.
                return sorted(pending)
        time.sleep(0.5)
    return sorted(pending)


def start_detached(ports: Ports) -> tuple[dict[str, int], list[str]]:
    """Start both servers in the background. Returns their process ids and the names that failed to come up."""
    stop()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    started: dict[str, subprocess.Popen[bytes]] = {}
    launched = servers(ports)
    for server in launched:
        # The log handle is inherited by the child, which keeps the file open after this process exits.
        with (LOG_DIR / f"{server.name}.log").open("wb") as log:
            # Its own session, so it outlives this terminal and `stop` can end the whole group by its id.
            started[server.name] = subprocess.Popen(
                server.cmd,
                cwd=env.REPO_ROOT,
                env={**env.tool_env(), **server.env},
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
    pids = {name: proc.pid for name, proc in started.items()}
    STATE_FILE.write_text(json.dumps(pids), encoding="utf-8")
    return pids, wait_ready(started, launched)


def _interrupt(_signum: int, _frame: object) -> None:
    """Turn a stop signal into the KeyboardInterrupt Ctrl-C raises, so the same cleanup runs."""
    raise KeyboardInterrupt


def run_foreground(ports: Ports | None = None) -> int:
    """Run both servers in this terminal until one exits, Ctrl-C, or a stop signal. Returns the exit code to report.

    The servers run in sessions of their own, so nothing that stops this process reaches them: a launcher such as
    Claude's preview pane sends SIGTERM, and a closed terminal SIGHUP. Both are handled like Ctrl-C, so the servers
    are always ended here rather than left holding their ports.
    """
    previous = {sig: signal.signal(sig, _interrupt) for sig in (signal.SIGTERM, signal.SIGHUP)}
    try:
        return _run_until_stopped(ports)
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


# The watchdog: leads the servers' process group, and ends the whole group once the pscore that started it is gone,
# by any means. Its parent's id changes when the parent exits, so no race with a reused process id is possible.
# pscore passes its own id rather than the watchdog asking once it runs: pscore may be killed before the watchdog's
# interpreter has started, and the id it would then read is whichever process adopted it, which never goes away.
_WATCHDOG = """
import os, signal, sys, time
parent = int(sys.argv[1])
while os.getppid() == parent:
    time.sleep(0.5)
os.killpg(0, signal.SIGTERM)
"""


def start_watchdog() -> subprocess.Popen[bytes]:
    """Start the watchdog as the leader of a new process group, for the servers to join."""
    return subprocess.Popen([sys.executable, "-c", _WATCHDOG, str(os.getpid())], process_group=0, stdin=subprocess.DEVNULL)


def _run_until_stopped(ports: Ports | None) -> int:
    """Start both servers and wait; whatever ends the wait, end both servers before returning.

    The servers share one process group of their own, led by a watchdog. The group keeps them out of the terminal's
    Ctrl-C, which would otherwise reach them before this cleanup, and lets one signal end both and everything they
    started. The watchdog covers what no handler here can: pscore killed outright (SIGKILL), as a launcher does when
    a polite stop takes too long.
    """
    watchdog = start_watchdog()
    group = watchdog.pid
    procs = [
        subprocess.Popen(s.cmd, cwd=env.REPO_ROOT, env={**env.tool_env(), **s.env}, process_group=group)
        for s in servers(ports)
    ]
    code = 0
    try:
        # Either server exiting ends the session: half a dev environment only produces confusing errors.
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        code = next((p.returncode for p in procs if p.returncode), 0)
    except KeyboardInterrupt:
        pass
    finally:
        _stop_group(group)
        for p in [*procs, watchdog]:
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(timeout=10)
    return code
