"""Durable worker delivery survives a process restart and rejects a stale acknowledgement."""

from datetime import timedelta

import pytest

from personascore.general.backend.work.tasks import Task
from personascore.ontology.backend.stored import now

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_delivery_claim_is_recovered_once_after_worker_loss(store):
    from personascore.general.backend.store.task_deliveries import DurableTaskQueue

    api = DurableTaskQueue(store.db)
    stamp = now()
    task = Task("score", {"project_id": "p"}, run_at=stamp, dedupe="run1")
    assert await api.put(task)
    assert not await api.put(task)
    first = await api.claim(stamp + timedelta(seconds=1))
    assert first and first.payload == task.payload
    restarted = DurableTaskQueue(store.db)
    assert await restarted.claim(stamp + timedelta(minutes=1)) is None
    second = await restarted.claim(stamp + timedelta(minutes=15))
    assert second and first.owner != second.owner
    await api.finish(first)
    assert await restarted.renew(second)
    await restarted.finish(second)
    assert await api.claim(stamp + timedelta(hours=1)) is None
