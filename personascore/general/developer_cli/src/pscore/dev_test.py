"""The dev servers' bookkeeping: their ports, their commands, their cleanup, and the state file `pscore stop` reads."""

import contextlib
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from pscore import dev, env


@pytest.fixture
def ports(monkeypatch):
    monkeypatch.setattr(env, "config_output", lambda *_: "[9101, 9102]")
    monkeypatch.setattr(env.shutil, "which", lambda _: "/usr/bin/pnpm")


@pytest.mark.unit
def test_the_servers_use_the_ports_from_application_settings(ports):
    api, web = dev.servers()
    assert api.name == "api"
    assert api.cmd[-2:] == ["--port", "9101"]
    assert api.url == "http://127.0.0.1:9101/api/health"
    assert web.name == "web"
    assert web.cmd == ["pnpm", "run", "dev", "--strictPort"]
    assert web.url == "http://localhost:9102/"


@pytest.mark.unit
def test_the_servers_run_on_the_ports_they_are_given(ports):
    api, web = dev.servers(dev.Ports(api=9201, web=9202))
    assert api.cmd[-2:] == ["--port", "9201"]
    assert api.url == "http://127.0.0.1:9201/api/health"
    assert web.url == "http://localhost:9202/"


@pytest.mark.unit
def test_both_servers_are_told_both_ports_over_what_env_names(ports):
    """Vite reads its own port and the API's from the environment before `.env`, so the chosen pair must reach it."""
    for server in dev.servers(dev.Ports(api=9201, web=9202)):
        assert server.env["PSCORE_API_PORT"] == "9201"
        assert server.env["PSCORE_WEB_PORT"] == "9202"


@pytest.mark.unit
def test_with_no_web_port_given_the_configured_ports_are_used(ports):
    assert dev.choose_ports(None) == dev.Ports(api=9101, web=9102)


@pytest.mark.unit
def test_a_given_web_port_keeps_the_configured_api_port_while_it_is_free(ports):
    assert dev.choose_ports(5600, is_free=lambda _: True, spare=lambda: 0) == dev.Ports(api=9101, web=5600)


@pytest.mark.unit
def test_a_given_web_port_moves_the_api_to_a_spare_port_when_its_own_is_taken(ports):
    """Another checkout's servers may hold the configured API port; a launcher that chose the web port cannot know."""
    assert dev.choose_ports(5600, is_free=lambda _: False, spare=lambda: 61000) == dev.Ports(api=61000, web=5600)


@pytest.mark.unit
def test_a_given_web_port_never_shares_the_api_port(ports):
    assert dev.choose_ports(9101, is_free=lambda _: True, spare=lambda: 61000) == dev.Ports(api=61000, web=9101)


@pytest.mark.unit
@pytest.mark.network
def test_a_port_a_socket_listens_on_is_not_free_and_a_spare_port_is():
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen()
        assert dev.port_free(held.getsockname()[1]) is False
    assert dev.port_free(dev.free_port()) is True


@pytest.mark.unit
def test_a_missing_or_broken_state_file_means_nothing_is_running(tmp_path):
    path = tmp_path / "dev.json"
    assert dev.read_state(path) == {}
    path.write_text("{not json")
    assert dev.read_state(path) == {}
    path.write_text(json.dumps(["a list"]))
    assert dev.read_state(path) == {}
    assert dev.stop(path) == []


@pytest.mark.unit
def test_stop_ignores_non_process_ids(tmp_path, monkeypatch):
    path = tmp_path / "dev.json"
    path.write_text(json.dumps({"api": -1, "web": 0, "other": True}))
    signalled = []
    monkeypatch.setattr(dev, "alive", lambda pid: signalled.append(pid) or True)
    monkeypatch.setattr(dev, "_stop_group", signalled.append)
    assert dev.stop(path) == []
    assert signalled == []


@pytest.mark.unit
def test_detached_start_cleans_up_when_the_second_command_cannot_start(tmp_path, monkeypatch):
    class Process:
        pid = 12345

        def wait(self, *, timeout):
            pass

    stopped = []
    starters = iter([Process()])

    def launch(*_args, **_kwargs):
        try:
            return next(starters)
        except StopIteration:
            raise FileNotFoundError("missing web executable") from None

    monkeypatch.setattr(dev, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(dev, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(dev, "_stop_group", stopped.append)
    monkeypatch.setattr(dev, "port_free", lambda _: True)
    monkeypatch.setattr(dev.subprocess, "Popen", launch)
    with pytest.raises(FileNotFoundError, match="missing web executable"):
        dev.start_detached(dev.Ports(9101, 9102))
    assert stopped == [12345]
    assert not dev.STATE_FILE.exists()


@pytest.mark.unit
def test_detached_restart_waits_for_the_previous_server_to_release_its_port(tmp_path, monkeypatch):
    released = []
    monkeypatch.setattr(dev, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(dev, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(dev, "_stop_detached", lambda _: ["api", "web"])
    monkeypatch.setattr(dev, "port_free", lambda port: port != 9101 or bool(released))
    monkeypatch.setattr(dev.time, "sleep", released.append)

    def launch(*_args, **_kwargs):
        assert released, "Started the replacement before the previous server released its port"
        raise OSError("fixture ends before spawning")

    monkeypatch.setattr(dev.subprocess, "Popen", launch)
    with pytest.raises(OSError, match="fixture ends"):
        dev.start_detached(dev.Ports(9101, 9102))


@pytest.mark.unit
def test_a_second_detached_start_or_stop_cannot_replace_state_mid_startup(tmp_path, monkeypatch):
    starting = threading.Event()
    finish = threading.Event()

    def launch_first(*_args, **_kwargs):
        starting.set()
        assert finish.wait(timeout=5)
        raise OSError("fixture ends before spawning")

    def spawn(*_args, **_kwargs):
        assert not starting.is_set(), "A second start entered process launch"
        return launch_first()

    monkeypatch.setattr(dev, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(dev, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(dev, "port_free", lambda _: True)
    monkeypatch.setattr(dev.subprocess, "Popen", spawn)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(dev.start_detached, dev.Ports(9101, 9102))
        try:
            assert starting.wait(timeout=5)
            with pytest.raises(dev.StartError, match="already in progress"):
                dev.start_detached(dev.Ports(9103, 9104))
            with pytest.raises(dev.StartError, match="already in progress"):
                dev.stop()
        finally:
            finish.set()
        with pytest.raises(OSError, match="fixture ends"):
            first.result(timeout=5)


@pytest.mark.unit
@pytest.mark.parametrize("entry", [27001, {"pid": 27001, "started": "earlier"}])
def test_stop_never_signals_a_stale_unowned_pid(tmp_path, monkeypatch, entry):
    path = tmp_path / "dev.json"
    path.write_text(json.dumps({"api": entry}))
    signalled = []
    monkeypatch.setattr(dev, "alive", lambda _: True)
    monkeypatch.setattr(dev, "process_identity", lambda pid: dev.ProcessIdentity(pid, "later", "unrelated-process"))
    monkeypatch.setattr(dev, "_stop_group", signalled.append)
    assert dev.stop(path) == []
    assert signalled == []


@pytest.mark.unit
def test_stop_recognizes_legacy_processes_only_from_the_same_checkout(tmp_path, monkeypatch):
    path = tmp_path / "dev.json"
    path.write_text(json.dumps({"api": 27001, "web": 27002}))
    commands = {27001: f"uv run uvicorn {dev.API_APP} --reload", 27002: "pnpm run dev --strictPort"}
    monkeypatch.setattr(dev, "process_identity", lambda pid: dev.ProcessIdentity(pid, "now", commands[pid]))
    monkeypatch.setattr(dev, "process_directory", lambda pid: env.REPO_ROOT if pid == 27001 else tmp_path)
    signalled = []
    monkeypatch.setattr(dev, "_stop_group", signalled.append)
    assert dev.stop(path) == ["api"]
    assert signalled == [27001]


@pytest.mark.unit
def test_nothing_answers_on_a_closed_port():
    assert dev.answers("http://127.0.0.1:9/") is False


@pytest.mark.component
@pytest.mark.subprocess
def test_stop_ends_the_recorded_processes_and_removes_the_state_file(tmp_path):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
    path = tmp_path / "dev.json"
    try:
        process = dev.process_identity(proc.pid)
        assert process is not None
        path.write_text(json.dumps({"api": {"pid": proc.pid, "started": process.started}, "web": 2**22 + 12345}))
        # Only the one that was running is reported; the stale id is ignored.
        assert dev.stop(path) == ["api"]
        assert proc.wait(timeout=10) != 0
        assert not path.exists()
    finally:
        proc.kill()


# Runs run_foreground with two stand-in servers that print their own process ids, and waits to be stopped.
_FOREGROUND = """
import sys
from pscore import dev
# The two servers share stdout. Publish each PID and newline in one pipe write even with PYTHONUNBUFFERED set.
server = [sys.executable, "-c", "import os, time; os.write(1, (str(os.getpid()) + chr(10)).encode()); time.sleep(60)"]
dev.servers = lambda ports=None: [dev.Server(name, server, "http://127.0.0.1:9/") for name in ("a", "b")]
sys.exit(dev.run_foreground())
"""


# Starts the watchdog and a stand-in server in its group, prints the server's id, and dies at once: before the
# watchdog's own interpreter has started, as when a launcher kills pscore dev moments after starting it.
_DIES_AT_ONCE = """
import os, subprocess, sys
from pscore import dev
watchdog = dev.start_watchdog()
server = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], process_group=watchdog.pid)
print(server.pid, flush=True)
os._exit(0)
"""


def _gone(pid: int) -> bool:
    """Whether a process has ended, allowing a few seconds for it to be signalled and reaped."""
    for _ in range(40):
        if not dev.alive(pid):
            return True
        time.sleep(0.25)
    return False


@pytest.mark.component
@pytest.mark.subprocess
@pytest.mark.parametrize("stop", [signal.SIGTERM, signal.SIGKILL], ids=["terminated", "killed"])
def test_a_stopped_foreground_run_takes_its_servers_with_it(stop):
    """No server outlives `pscore dev`, however it is stopped.

    A launcher such as Claude's preview pane stops it with SIGTERM, or kills it outright. The servers run apart from
    it, so unless something ends them they keep holding their ports and block the next start.
    """
    runner = subprocess.Popen([sys.executable, "-c", _FOREGROUND], stdout=subprocess.PIPE, text=True)
    children: list[int] = []
    try:
        assert runner.stdout is not None
        children = [int(runner.stdout.readline()) for _ in range(2)]
        assert all(dev.alive(pid) for pid in children)
        runner.send_signal(stop)
        runner.wait(timeout=20)
        for pid in children:
            assert _gone(pid), f"server {pid} outlived pscore dev"
    finally:
        runner.kill()
        for pid in children:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)


@pytest.mark.component
@pytest.mark.subprocess
def test_the_watchdog_ends_the_servers_even_when_pscore_dies_before_it_has_started():
    """The watchdog knows its parent from the start, not from asking once it runs, when the parent may be gone."""
    runner = subprocess.Popen([sys.executable, "-c", _DIES_AT_ONCE], stdout=subprocess.PIPE, text=True)
    server = 0
    try:
        assert runner.stdout is not None
        server = int(runner.stdout.readline())
        runner.wait(timeout=20)
        assert _gone(server), f"server {server} outlived pscore dev"
    finally:
        runner.kill()
        if server:
            with contextlib.suppress(ProcessLookupError):
                os.kill(server, signal.SIGKILL)
