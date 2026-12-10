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
import fcntl
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from pscore import env

STATE_FILE = env.LOCAL_DIR / "dev.json"
LOG_DIR = env.LOCAL_DIR / "logs"
READY_SECONDS = 90
RESTART_SECONDS = 5
API_APP = "personascore.general.backend.api.app:app"


class StartError(RuntimeError):
    """The configured dev servers cannot start."""


@contextlib.contextmanager
def detached_lock(state_path: Path) -> Iterator[None]:
    """Serialize detached server changes without waiting for a second terminal."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with state_path.with_suffix(".lock").open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise StartError("A detached dev start or stop is already in progress in this checkout.") from exc
        yield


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


@dataclass(frozen=True)
class DetachedProcess:
    """A recorded session leader, with a start time when written by this CLI version."""

    pid: int
    started: str | None = None


@dataclass(frozen=True)
class ProcessIdentity:
    """The process information available on both macOS and Linux."""

    group: int
    started: str
    command: str


def configured_ports() -> Ports:
    """Resolve ports alongside the rest of the application's settings."""
    api, web = json.loads(env.config_output("ports"))
    return Ports(api=api, web=web)


def port_free(port: int) -> bool:
    """Whether a server could listen on this local port now. uvicorn and Vite both listen on the loopback address."""
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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


def check_ports(ports: Ports, *, wait_seconds: float = 0) -> None:
    """Explain a port conflict before launching, allowing previous servers to shut down."""
    if ports.api == ports.web:
        raise StartError(
            f"The API and web app both use port {ports.web}. Set PSCORE_API_PORT and PSCORE_WEB_PORT to different values."
        )
    deadline = time.monotonic() + wait_seconds
    for server, port, setting in (("API", ports.api, "PSCORE_API_PORT"), ("web app", ports.web, "PSCORE_WEB_PORT")):
        while not port_free(port):
            if time.monotonic() >= deadline:
                raise StartError(f"Port {port} for the {server} is already in use. Stop its server or change {setting}.")
            time.sleep(0.1)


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


def read_state(path: Path | None = None) -> dict[str, DetachedProcess]:
    """Read recorded server identities, accepting the PID-only format from earlier versions."""
    path = path or STATE_FILE
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        # A half-written or hand-edited file is the same as no file: nothing we can stop by id.
        return {}
    if not isinstance(stored, dict):
        return {}
    state = {}
    for name, entry in stored.items():
        if name not in {"api", "web"}:
            continue
        if isinstance(entry, dict):
            pid, started = entry.get("pid"), entry.get("started")
            if not isinstance(started, str) or not started:
                continue
        else:
            pid, started = entry, None
        if type(pid) is int and 1 < pid < 2**31:
            state[name] = DetachedProcess(pid, started)
    return state


def process_identity(pid: int) -> ProcessIdentity | None:
    """Read the process group and start time of a possible dev server."""
    result = subprocess.run(
        ["ps", "-ww", "-p", str(pid), "-o", "pgid=", "-o", "lstart=", "-o", "command="],
        env={**env.tool_env(), "LC_ALL": "C"},
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        return None
    fields = result.stdout.split(maxsplit=6)
    if len(fields) != 7 or not fields[0].isdigit():
        return None
    return ProcessIdentity(int(fields[0]), " ".join(fields[1:6]), fields[6].strip())


def process_directory(pid: int) -> Path | None:
    """Locate a server's checkout when checking an old PID-only record."""
    try:
        if sys.platform != "darwin":
            return Path(f"/proc/{pid}/cwd").resolve(strict=True)
        result = subprocess.run(
            ["lsof", "-a", "-d", "cwd", "-p", str(pid), "-Fn"], capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    return next((Path(line[1:]).resolve() for line in result.stdout.splitlines() if line.startswith("n/")), None)


def owns_process(name: str, recorded: DetachedProcess) -> bool:
    """Verify a recorded server before signalling a reused process ID."""
    process = process_identity(recorded.pid)
    if not process or process.group != recorded.pid:
        return False
    if recorded.started is not None:
        return recorded.started == process.started
    if name == "api":
        known_command = f"run uvicorn {API_APP} --reload" in process.command
    else:
        known_command = "pnpm" in process.command and "run dev --strictPort" in process.command
    return known_command and process_directory(recorded.pid) == env.REPO_ROOT


def _stop_group(pid: int) -> None:
    """End a server and everything it started (uvicorn's reloader and Vite both run children)."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGTERM)


def stop(path: Path | None = None) -> list[str]:
    """Stop the detached servers. Returns the names of those that were running."""
    path = path or STATE_FILE
    with detached_lock(path):
        return _stop_detached(path)


def _stop_detached(path: Path) -> list[str]:
    """Stop the recorded servers while the state is locked."""
    running = {name: process.pid for name, process in read_state(path).items() if owns_process(name, process)}
    for pid in running.values():
        _stop_group(pid)
    path.unlink(missing_ok=True)
    return list(running)


def wait_ready(
    started: dict[str, subprocess.Popen[bytes]], launched: list[Server], seconds: int = READY_SECONDS
) -> list[str]:
    """Wait until every server answers. Returns the names that did not: exited early, or still silent at the end."""
    pending = {s.name: s.url for s in launched if s.name in started}
    deadline = time.monotonic() + seconds
    while pending and time.monotonic() < deadline:
        exited = {name for name, proc in started.items() if proc.poll() is not None}
        if exited:
            return sorted(pending.keys() | exited)
        for name, url in list(pending.items()):
            if answers(url):
                del pending[name]
        time.sleep(0.5)
    return sorted(pending)


def start_detached(ports: Ports) -> tuple[dict[str, int], list[str]]:
    """Start both servers in the background. Returns their process ids and the names that failed to come up."""
    with detached_lock(STATE_FILE):
        return _start_detached(ports)


def _start_detached(ports: Ports) -> tuple[dict[str, int], list[str]]:
    """Start both servers while exclusively holding the detached state."""
    stopped = _stop_detached(STATE_FILE)
    check_ports(ports, wait_seconds=RESTART_SECONDS if stopped else 0)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    started: dict[str, subprocess.Popen[bytes]] = {}
    ready = False
    try:
        launched = servers(ports)
        for server in launched:
            # Its own session, so it outlives this terminal and `stop` can end the whole group by its id.
            with (LOG_DIR / f"{server.name}.log").open("wb") as log:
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
        state = {}
        for name, pid in pids.items():
            identity = process_identity(pid)
            if not identity or identity.group != pid:
                return pids, [name]
            state[name] = {"pid": pid, "started": identity.started}
        STATE_FILE.write_text(json.dumps(state), encoding="utf-8")
        pending = wait_ready(started, launched)
        ready = not pending
        return pids, pending
    finally:
        if not ready:
            for proc in started.values():
                _stop_group(proc.pid)
            STATE_FILE.unlink(missing_ok=True)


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
    procs: list[subprocess.Popen[bytes]] = []
    code = 0
    try:
        for server in servers(ports):
            procs.append(
                subprocess.Popen(server.cmd, cwd=env.REPO_ROOT, env={**env.tool_env(), **server.env}, process_group=group)
            )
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
