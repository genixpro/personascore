# pyright: strict
"""Tasks, the registry of what runs them, and the queues they wait on.

A task is only a name and a JSON payload, never a function reference, because in the cloud it is carried by Cloud
Tasks to a separate worker process (cloud_tasks.py) that looks the name up in the same registry.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from personascore.general.backend.config import get_settings
from personascore.general.backend.work.tasks import Task, WorkQueue
from personascore.ontology.backend import now

log = logging.getLogger(__name__)

Handler = Callable[..., Awaitable[Any]]


class UnknownTaskError(KeyError):
    """No handler is registered under this task name (a typo, or the handler's module was never imported)."""


# --------------------------------------------------------------------------- #
# Registry
# --------------------------------------------------------------------------- #

# Filled at import time by @task decorators. A process can only run tasks whose modules it has imported, which is
# why the worker and the API both import personascore.general.backend.worker.
_TASKS: dict[str, Handler] = {}


def task(name: str) -> Callable[[Handler], Handler]:
    """Register the coroutine function that runs tasks called `name`. Its keyword arguments are the payload."""

    def register(fn: Handler) -> Handler:
        _TASKS[name] = fn
        return fn

    return register


# Periodic work that rides on the sweep (Cloud Scheduler every five minutes in the cloud, the local sweeper in
# development), registered with @sweeper by the module that owns it, so the sweep need not import every module that
# has something periodic to do. Like tasks, a process runs only the sweepers of modules it has imported.
_SWEEPERS: list[Callable[[], Awaitable[object]]] = []


def sweeper(fn: Callable[[], Awaitable[object]]) -> Callable[[], Awaitable[object]]:
    """Register a coroutine function to run on every sweep, after the projects are swept."""
    _SWEEPERS.append(fn)
    return fn


async def run_sweepers() -> None:
    """Run every registered sweeper; one that fails is logged and the others still run."""
    for fn in _SWEEPERS:
        try:
            await fn()
        except Exception:
            log.exception("sweeper %s failed", getattr(fn, "__name__", fn))


async def dispatch(name: str, payload: dict[str, Any] | None = None) -> object:
    """Run a task now, in this process. Raises UnknownTaskError for an unregistered name."""
    if name not in _TASKS:
        raise UnknownTaskError(name)
    return await _TASKS[name](**(payload or {}))


async def enqueue(
    name: str,
    payload: dict[str, Any] | None = None,
    *,
    delay: timedelta | None = None,
    at: datetime | None = None,
    dedupe: str | None = None,
) -> bool:
    """Queue a task to run later, at `at` or after `delay`. Returns False if it was a duplicate."""
    # Check the name here, in the process that queues it, so a typo fails at the call site instead of in a worker
    # minutes later.
    if name not in _TASKS:
        raise UnknownTaskError(name)
    run_at = at if at is not None else (now() + delay if delay else None)
    return await get_queue().put(Task(name=name, payload=dict(payload or {}), run_at=run_at, dedupe=dedupe))


# --------------------------------------------------------------------------- #
# Queues that live in this process
# --------------------------------------------------------------------------- #


class MemoryQueue:
    """Holds tasks until asked to run them. For tests."""

    def __init__(self) -> None:
        self.tasks: list[Task] = []
        self._seen: set[str] = set()

    async def put(self, task: Task) -> bool:
        """Hold the task; False if its dedupe name was ever used on this queue."""
        # Remembers every dedupe name for the queue's lifetime, like Cloud Tasks refusing a recently used task name,
        # so tests see the same duplicate behaviour as the cloud.
        name = task.dedupe_name
        if name is not None:
            if name in self._seen:
                return False
            self._seen.add(name)
        self.tasks.append(task)
        return True

    def named(self, name: str) -> list[Task]:
        """The queued tasks called `name`, for assertions in tests."""
        return [t for t in self.tasks if t.name == name]

    async def run(self, at: datetime | None = None) -> int:
        """Run the tasks due at `at` (default: every task, whenever it was due). Returns how many ran."""
        # Take the due tasks off the queue before running any, so tasks they enqueue wait for the next `run` call
        # instead of running in this one (which could loop for ever on a task that re-queues itself).
        due = [t for t in self.tasks if at is None or t.run_at is None or t.run_at <= at]
        self.tasks = [t for t in self.tasks if t not in due]
        for t in due:
            await dispatch(t.name, t.payload)
        return len(due)


class LocalQueue:
    """Runs each task on the event loop of the process that queued it, after its delay.

    For local development: nothing survives a restart, which the sweep task makes up for
    wherever one is scheduled.
    """

    def __init__(self) -> None:
        # Dedupe names of tasks still sleeping until their time, with the asyncio task holding each; see `_run` and
        # `_release` for when a name leaves.
        self._waiting: dict[str, asyncio.Task[None]] = {}
        # Keep strong references until completion. The flag changes once the scheduled delay has elapsed.
        self._dispatched: dict[asyncio.Task[None], bool] = {}

    async def put(self, task: Task) -> bool:
        """Run the task on this event loop when it is due; False if one with its dedupe name is still waiting."""
        name = task.dedupe_name
        if name is not None and name in self._waiting:
            return False
        # Started at once and left to sleep until due, so `put` returns without waiting for the task to run.
        running = asyncio.create_task(self._run(task), name=f"work-{task.name}")
        self._dispatched[running] = False
        running.add_done_callback(self._dispatched.pop)
        if name is not None:
            self._waiting[name] = running
            # A callback, not a `finally` in `_run`: a task cancelled before its first step never enters `_run`.
            running.add_done_callback(lambda done: self._release(name, done))
        return True

    async def finish_active(self) -> None:
        """Let dispatched handlers finish their writes before a foreground caller closes its storage."""
        running = [task for task, dispatched in self._dispatched.items() if dispatched]
        if running:
            await asyncio.gather(*running)

    def _release(self, name: str, holder: asyncio.Task[None]) -> None:
        """Give `name` back if `holder` still holds it: the task started, or ended (cancelled, say) before it did.

        Checked by identity, because once the holder has started, a later task with the same key may hold the name,
        and that one must keep it.
        """
        if self._waiting.get(name) is holder:
            del self._waiting[name]

    async def _run(self, task: Task) -> None:
        try:
            # A run_at already past sleeps zero seconds, which still yields to the caller before the work starts.
            if task.run_at is not None:
                await asyncio.sleep(max(0.0, (task.run_at - now()).total_seconds()))
            # Forget the dedupe name as the task starts, not when it ends, so a change made while it runs can queue
            # a follow-up under the same key. Settle's keys name a time window or a run, so repeats stay rare. A task
            # that ends before this point (cancelled while it waits) gives the name back in `put`'s done callback.
            current = asyncio.current_task()
            if current is not None:
                self._dispatched[current] = True
                if task.dedupe_name is not None:
                    self._release(task.dedupe_name, current)
            await dispatch(task.name, task.payload)
        # Nobody awaits this task, so an exception would otherwise vanish as "Task exception was never retrieved".
        # There is no retry here; the sweep re-queues projects that are still owed a pass.
        except Exception:
            log.exception("task %s failed", task.name)


class _Chosen:
    """The process's queue, chosen once (a class attribute rather than a module global that functions rebind)."""

    queue: WorkQueue | None = None


def get_queue() -> WorkQueue:
    """The queue chosen by the `work_backend` setting: local | memory | cloud_tasks."""
    # Chosen once per process, on first use, so importing this module never reads settings or loads cloud clients.
    if _Chosen.queue is None:
        backend = get_settings().work_backend
        if backend == "cloud_tasks":
            # Imported lazily so local and test processes never load the Cloud Tasks client library.
            from personascore.general.backend.work.cloud_tasks import CloudTasksQueue  # noqa: PLC0415  # see above

            _Chosen.queue = CloudTasksQueue()
        elif backend == "database":
            from personascore.general.backend.store import Store  # noqa: PLC0415 -- choose configured storage lazily

            _Chosen.queue = Store().deliveries
        elif backend == "memory":
            _Chosen.queue = MemoryQueue()
        # Anything else, including the default "local", runs tasks on this process's event loop.
        else:
            _Chosen.queue = LocalQueue()
    return _Chosen.queue


def set_queue(queue: WorkQueue | None) -> None:
    """Use this queue from now on (tests). None goes back to the one the settings name."""
    _Chosen.queue = queue
