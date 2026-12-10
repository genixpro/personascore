# pyright: strict
"""Background work: named tasks, a queue to put them on, and leases.

    from personascore.general.backend import work

    @work.task("project.settle")
    async def settle(project_id: str) -> None: ...

    await work.enqueue("project.settle", {"project_id": project_id}, delay=timedelta(seconds=60), dedupe="...")

    async with work.lease(db, f"project:{project_id}") as held:
        if held is None:
            return  # someone else is already doing it

This package is the only place that knows where a task runs. Locally that is a task on the
server's event loop; in the cloud Cloud Tasks holds the task, retries it, and starts the
worker job to run it. A task is delivered at least once, so every task must be safe to run
twice and should take a lease on whatever it works on.
"""

from personascore.general.backend.work.leases import Lease, lease, lease_state, live
from personascore.general.backend.work.queue import (
    LocalQueue,
    MemoryQueue,
    UnknownTaskError,
    dispatch,
    enqueue,
    get_queue,
    run_sweepers,
    set_queue,
    sweeper,
    task,
)
from personascore.general.backend.work.tasks import Task

__all__ = [
    "Lease",
    "LocalQueue",
    "MemoryQueue",
    "Task",
    "UnknownTaskError",
    "dispatch",
    "enqueue",
    "get_queue",
    "lease",
    "lease_state",
    "live",
    "run_sweepers",
    "set_queue",
    "sweeper",
    "task",
]
