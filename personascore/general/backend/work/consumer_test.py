"""Interrupted and failed worker deliveries remain eligible for another worker."""

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from personascore.general.backend.work import consumer
from personascore.general.backend.work.tasks import Task
from personascore.ontology.backend.stored import now

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_interrupted_handler_can_be_replayed_by_a_new_consumer(store, monkeypatch):
    queue = store.task_deliveries
    await queue.put(Task("offline", {"job": "one"}))
    claimed = await queue.claim(now())
    entered = asyncio.Event()

    async def interrupted(*_args):
        entered.set()
        await asyncio.Future()

    monkeypatch.setattr(consumer, "dispatch", interrupted)
    worker = asyncio.create_task(consumer.deliver(queue, claimed))
    await asyncio.wait_for(entered.wait(), timeout=5)
    worker.cancel()
    with pytest.raises(asyncio.CancelledError):
        await worker
    recovered = await queue.claim(now() + timedelta(minutes=6))
    assert recovered and recovered.owner != claimed.owner
    dispatch = AsyncMock()
    monkeypatch.setattr(consumer, "dispatch", dispatch)
    await consumer.deliver(queue, recovered)
    dispatch.assert_awaited_once_with("offline", {"job": "one"})
    assert await queue.claim(now() + timedelta(hours=1)) is None


async def test_consumer_continues_after_a_handler_failure(store, monkeypatch):
    events = []
    completed = asyncio.Event()

    async def dispatch(_name, payload):
        events.append(payload["job"])
        if len(events) == 2:
            completed.set()
        if payload["job"] == "failed":
            raise ValueError("test failure")

    monkeypatch.setattr(consumer, "dispatch", dispatch)
    await store.task_deliveries.put(Task("check", {"job": "failed"}))
    await store.task_deliveries.put(Task("check", {"job": "next"}))
    worker = asyncio.create_task(consumer.consume(store))
    try:
        await asyncio.wait_for(completed.wait(), timeout=5)
    finally:
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker
    assert sorted(events) == ["failed", "next"]
