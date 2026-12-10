"""The Cloud Tasks queue (cloud_tasks.py): what it asks of the Cloud Tasks API when it creates a task."""

from __future__ import annotations

from typing import Any

import pytest

from personascore.general.backend.work.cloud_tasks import CREATE_TIMEOUT_SECONDS, CloudTasksQueue

# A fake client stands in for Google's, so nothing reaches the network.
pytestmark = pytest.mark.unit

# Cloud Tasks refuses a CreateTask call whose deadline is more than 30 seconds away
# ("The deadline cannot be more than 30s in the future").
CLOUD_TASKS_DEADLINE_LIMIT = 30


class _RecordingClient:
    """Stands in for CloudTasksAsyncClient and keeps the keyword arguments of each create_task call."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def create_task(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)


async def test_task_creation_asks_for_a_deadline_cloud_tasks_accepts():
    """The RPC timeout leaves room under Cloud Tasks's 30-second deadline limit.

    The client turns the timeout into a deadline when it sends the call, so the deadline Cloud Tasks sees is the
    timeout plus the time the call took to reach it. A timeout of exactly 30 seconds therefore arrives a few
    milliseconds over the limit and is refused with a 400 at random, which failed live uploads on 2026-12-03.
    """
    queue = CloudTasksQueue()
    client = _RecordingClient()
    queue._client = client  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage]  # the fake replaces Google's client

    await queue._create("projects/p/locations/l/queues/q", {"http_request": {"url": "https://example.test"}})  # pyright: ignore[reportPrivateUsage]  # the call under test

    assert len(client.calls) == 1, f"expected one create_task call, got {len(client.calls)}"
    timeout = client.calls[0].get("timeout")
    assert timeout == CREATE_TIMEOUT_SECONDS, f"expected timeout={CREATE_TIMEOUT_SECONDS}, create_task got {timeout}"
    assert CREATE_TIMEOUT_SECONDS <= CLOUD_TASKS_DEADLINE_LIMIT - 5, (
        f"expected a timeout at least 5 s under Cloud Tasks's {CLOUD_TASKS_DEADLINE_LIMIT} s limit, "
        f"got {CREATE_TIMEOUT_SECONDS} s"
    )
