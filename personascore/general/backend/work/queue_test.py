"""The task registry and the in-process queues (queue.py): dispatch, dedupe, due times, sweepers and the choice of queue."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

import pytest

from personascore.general.backend import work
from personascore.general.backend.config import Settings
from personascore.general.backend.work import queue as queue_module
from personascore.general.backend.work.cloud_tasks import CloudTasksQueue
from personascore.ontology.backend import now

# One queue on this test's own event loop; no store, no network.
pytestmark = pytest.mark.unit


async def test_a_task_cancelled_while_waiting_gives_its_dedupe_name_back():
    """A waiting task cancelled (the process shutting down a loop, a test tearing one down) must not hold its name.

    Otherwise every later task with that dedupe key would be dropped as a duplicate for the rest of the process.
    """

    @work.task("test.queue.cancelled")
    async def nothing() -> None:
        return None

    local = work.LocalQueue()
    later = work.Task("test.queue.cancelled", run_at=now() + timedelta(hours=1), dedupe="k")
    assert await local.put(later) is True, "the first task with a dedupe key must be queued"
    # The queue names its asyncio task after the work task, so the test can find and cancel it without its internals.
    (waiting,) = [t for t in asyncio.all_tasks() if t.get_name() == "work-test.queue.cancelled"]
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    assert await local.put(work.Task("test.queue.cancelled", dedupe="k")) is True, (
        "after the waiting task was cancelled, a new task with its dedupe key must be queued, not dropped"
    )
    await asyncio.sleep(0)


def _register(monkeypatch: pytest.MonkeyPatch, name: str, calls: list[dict[str, Any]], *, fail: bool = False) -> None:
    """Register a handler for `name` that records its payload (and raises if `fail`), removed after the test."""

    async def handler(**payload: Any) -> str:
        calls.append(payload)
        if fail:
            raise RuntimeError(f"{name} broke")
        return f"ran {name}"

    monkeypatch.setitem(queue_module._TASKS, name, handler)  # the registry is what is under test


async def test_dispatch_runs_the_handler_with_the_payload_as_keywords(monkeypatch):
    """A task's JSON payload becomes the handler's keyword arguments, and its result is returned."""
    calls: list[dict[str, Any]] = []
    _register(monkeypatch, "test.queue.echo", calls)
    result = await work.dispatch("test.queue.echo", {"project_id": "project_a"})
    assert (calls, result) == ([{"project_id": "project_a"}], "ran test.queue.echo"), f"got calls {calls}, result {result}"


async def test_an_unregistered_task_fails_where_it_is_queued_not_in_a_worker(queue):
    """Both dispatch and enqueue refuse an unknown name, and enqueue queues nothing, so a typo fails at once."""
    with pytest.raises(work.UnknownTaskError):
        await work.dispatch("test.queue.no-such-task")
    with pytest.raises(work.UnknownTaskError):
        await work.enqueue("test.queue.no-such-task", {"x": 1})
    assert queue.tasks == [], f"an unknown task must not be queued; got {queue.tasks}"


async def test_enqueue_runs_at_the_given_time_or_after_the_delay(monkeypatch, queue):
    """`at` wins over `delay`; a delay alone runs that long from now; neither means as soon as possible."""
    _register(monkeypatch, "test.queue.later", [])
    at = now() + timedelta(days=1)
    before = now()
    await work.enqueue("test.queue.later", at=at, delay=timedelta(seconds=5))
    await work.enqueue("test.queue.later", delay=timedelta(minutes=10))
    await work.enqueue("test.queue.later")
    explicit, delayed, soon = (t.run_at for t in queue.tasks)
    assert explicit == at, f"an explicit time must be kept as given, got {explicit}"
    assert delayed is not None and timedelta(minutes=10) <= delayed - before < timedelta(minutes=11), (
        f"a 10-minute delay must run about 10 minutes from now, got {delayed} (queued at {before})"
    )
    assert soon is None, f"no time and no delay means as soon as possible (None), got {soon}"


async def test_the_memory_queue_drops_a_reused_dedupe_key_for_good(monkeypatch, queue):
    """Like Cloud Tasks, a dedupe key once used is refused even after the task ran; tasks without one always queue."""
    calls: list[dict[str, Any]] = []
    _register(monkeypatch, "test.queue.dedupe", calls)
    assert await work.enqueue("test.queue.dedupe", dedupe="w1") is True, "the first use of a key must queue"
    assert await work.enqueue("test.queue.dedupe", dedupe="w1") is False, "a second use of a key must be dropped"
    assert await work.enqueue("test.queue.dedupe", dedupe="w2") is True, "a different key must queue"
    await queue.run()
    assert await work.enqueue("test.queue.dedupe", dedupe="w1") is False, "a key stays used after its task ran"
    assert await work.enqueue("test.queue.dedupe") is True, "a task without a key is never a duplicate"
    assert len(queue.named("test.queue.dedupe")) == 1, f"only the keyless task should wait; got {queue.tasks}"


async def test_the_memory_queue_runs_only_what_is_due(monkeypatch, queue):
    """run(at) runs the tasks due by `at` (and those with no time) and leaves later ones queued."""
    calls: list[dict[str, Any]] = []
    _register(monkeypatch, "test.queue.due", calls)
    t0 = now()
    await work.enqueue("test.queue.due", {"n": "asap"})
    await work.enqueue("test.queue.due", {"n": "soon"}, at=t0 + timedelta(minutes=1))
    await work.enqueue("test.queue.due", {"n": "later"}, at=t0 + timedelta(hours=1))
    assert await queue.run(at=t0 + timedelta(minutes=5)) == 2, "two tasks were due five minutes in"
    assert calls == [{"n": "asap"}, {"n": "soon"}], f"the due tasks must run in queue order; got {calls}"
    assert [t.payload for t in queue.tasks] == [{"n": "later"}], f"the later task must stay queued; got {queue.tasks}"


async def test_tasks_queued_by_a_running_task_wait_for_the_next_run(monkeypatch, queue):
    """A task that queues another (or itself) does not make run() loop: the new task runs on the next call."""
    calls: list[dict[str, Any]] = []

    async def requeue(**payload: Any) -> None:
        calls.append(payload)
        await work.enqueue("test.queue.requeue", {"round": payload["round"] + 1})

    monkeypatch.setitem(queue_module._TASKS, "test.queue.requeue", requeue)  # see _register
    await work.enqueue("test.queue.requeue", {"round": 1})
    assert await queue.run() == 1, "only the task queued before run() may run in it"
    assert [t.payload for t in queue.tasks] == [{"round": 2}], f"the follow-up must wait; got {queue.tasks}"


async def test_a_failing_sweeper_does_not_stop_the_others(monkeypatch, caplog):
    """Every sweeper runs on each sweep; one that raises is logged by name and the rest still run."""
    ran: list[str] = []

    async def broken() -> None:
        ran.append("broken")
        raise RuntimeError("source sync failed")

    async def fine() -> None:
        ran.append("fine")

    monkeypatch.setattr(queue_module, "_SWEEPERS", [])
    work.sweeper(broken)
    work.sweeper(fine)
    with caplog.at_level(logging.ERROR, logger=queue_module.__name__):
        await work.run_sweepers()
    assert ran == ["broken", "fine"], f"every sweeper must run in registration order; got {ran}"
    assert "sweeper broken failed" in caplog.text, f"the failure must be logged by name; got {caplog.text!r}"


async def test_the_local_queue_refuses_a_key_only_while_its_task_waits(monkeypatch):
    """A key is held while its task sleeps; once the task starts, a follow-up with the same key can be queued."""
    started = asyncio.Event()
    finish = asyncio.Event()

    async def slow() -> None:
        started.set()
        await finish.wait()

    monkeypatch.setitem(queue_module._TASKS, "test.queue.local", slow)  # see _register
    local = work.LocalQueue()
    assert await local.put(work.Task("test.queue.local", dedupe="k")) is True, "the first task must be queued"
    assert await local.put(work.Task("test.queue.local", dedupe="k")) is False, "the key is held until it starts"
    await asyncio.wait_for(started.wait(), timeout=5)
    assert await local.put(work.Task("test.queue.local", dedupe="k", run_at=now() + timedelta(hours=1))) is True, (
        "once the first task has started, its key must be free for a follow-up"
    )
    finish.set()
    for t in [t for t in asyncio.all_tasks() if t.get_name() == "work-test.queue.local"]:
        t.cancel()  # the follow-up sleeps for an hour; don't leave it on the loop


async def test_a_failing_local_task_is_logged_not_lost(monkeypatch, caplog):
    """Nobody awaits a local task, so its exception is logged with the task's name rather than vanishing."""
    calls: list[dict[str, Any]] = []
    _register(monkeypatch, "test.queue.broken", calls, fail=True)
    local = work.LocalQueue()
    with caplog.at_level(logging.ERROR, logger=queue_module.__name__):
        await local.put(work.Task("test.queue.broken", {"project_id": "project_a"}))
        (running,) = [t for t in asyncio.all_tasks() if t.get_name() == "work-test.queue.broken"]
        await running  # must not raise: the queue handles the failure
    assert calls == [{"project_id": "project_a"}], f"the task must have run with its payload; got {calls}"
    assert "task test.queue.broken failed" in caplog.text, f"the failure must be logged; got {caplog.text!r}"


@pytest.mark.parametrize(
    ("backend", "kind"),
    [("cloud_tasks", CloudTasksQueue), ("memory", work.MemoryQueue), ("local", work.LocalQueue), ("x", work.LocalQueue)],
)
def test_the_queue_is_chosen_once_from_the_work_backend_setting(monkeypatch, backend, kind):
    """WORK_BACKEND picks the queue on first use (unknown values run locally), and later calls get the same one."""
    monkeypatch.setattr(queue_module, "get_settings", lambda: Settings(work_backend=backend))
    work.set_queue(None)  # forget the test's memory queue; the autouse fixture resets it afterwards
    chosen = work.get_queue()
    assert isinstance(chosen, kind), f"work_backend={backend!r} must give {kind.__name__}, got {type(chosen).__name__}"
    assert work.get_queue() is chosen, "the queue must be chosen once per process"


async def test_terminal_command_waits_for_running_worker_cleanup(monkeypatch):
    """A CLI invocation can wait for settlement and lease release after the job records its final state."""
    local = work.LocalQueue()
    finished, release = asyncio.Event(), asyncio.Event()

    async def handler():
        finished.set()
        await release.wait()

    monkeypatch.setitem(queue_module._TASKS, "test.queue.cleanup", handler)
    await local.put(work.Task("test.queue.cleanup", dedupe="current"))
    await finished.wait()
    waiting = asyncio.create_task(local.finish_active())
    await asyncio.sleep(0)
    assert not waiting.done()
    release.set()
    await waiting
