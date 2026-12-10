# pyright: strict
"""Run the single-server queue, renewing the delivery while its domain handler is active."""

import asyncio
import logging

from personascore.general.backend.store import Store
from personascore.general.backend.store.task_deliveries import DurableTaskQueue, TaskDelivery
from personascore.general.backend.work.queue import dispatch, run_sweepers
from personascore.ontology.backend.stored import now

log = logging.getLogger(__name__)


async def _renew(queue: DurableTaskQueue, delivery: TaskDelivery) -> None:
    while True:
        await asyncio.sleep(30)
        if not await queue.renew(delivery):
            raise RuntimeError("Worker delivery lease expired.")


async def deliver(queue: DurableTaskQueue, delivery: TaskDelivery) -> None:
    """A failed handler or lost heartbeat leaves the row for recovery."""
    async with asyncio.TaskGroup() as tasks:
        heartbeat = tasks.create_task(_renew(queue, delivery))
        try:
            await dispatch(delivery.name, delivery.payload)
        finally:
            heartbeat.cancel()
    await queue.finish(delivery)


async def consume(store: Store) -> None:
    """Poll the shared queue and run the ordinary maintenance sweeps on this installation."""
    loop = asyncio.get_running_loop()
    next_sweep = loop.time() + 300
    while True:
        if loop.time() >= next_sweep:
            await run_sweepers()
            next_sweep = loop.time() + 300
        # Each poll competes atomically with other workers, even after a service restart.
        delivery = await store.task_deliveries.claim(now())
        if not delivery:
            await asyncio.sleep(1)
            continue
        try:
            await deliver(store.task_deliveries, delivery)
        except Exception:
            log.exception("Delivery of %s failed and will be retried", delivery.name)
