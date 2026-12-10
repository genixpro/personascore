# pyright: strict
"""Run the single-server queue, renewing the delivery while its domain handler is active."""

import asyncio
import logging

from personascore.general.backend.store import Store
from personascore.general.backend.store.deliveries import Deliveries, Delivery
from personascore.general.backend.work.queue import dispatch, run_sweepers
from personascore.ontology.backend.stored import now

log = logging.getLogger(__name__)


async def _renew(queue: Deliveries, job: Delivery) -> None:
    while True:
        await asyncio.sleep(30)
        if not await queue.renew(job):
            raise RuntimeError("Worker delivery lease expired.")


async def deliver(queue: Deliveries, job: Delivery) -> None:
    """A failed handler or lost heartbeat leaves the row for recovery."""
    async with asyncio.TaskGroup() as tasks:
        heartbeat = tasks.create_task(_renew(queue, job))
        try:
            await dispatch(job.name, job.payload)
        finally:
            heartbeat.cancel()
    await queue.finish(job)


async def consume(store: Store) -> None:
    """Poll the shared queue and run the ordinary maintenance sweeps on this installation."""
    loop = asyncio.get_running_loop()
    next_sweep = loop.time() + 300
    while True:
        if loop.time() >= next_sweep:
            await run_sweepers()
            next_sweep = loop.time() + 300
        # Each poll competes atomically with other workers, even after a service restart.
        job = await store.deliveries.claim(now())
        if not job:
            await asyncio.sleep(1)
            continue
        try:
            await deliver(store.deliveries, job)
        except Exception:
            log.exception("Delivery of %s failed and will be retried", job.name)
