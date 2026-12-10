"""The worker's command line: which invocations it accepts, and that it runs the named task or the sweepers."""

from __future__ import annotations

from typing import Any

import pytest

from personascore.general.backend import work, worker

# main() with the store, the file store and the task registry replaced: no database and no real task.
pytestmark = pytest.mark.unit


class _Store:
    """Stands in for Store: records that the indexes were ensured."""

    indexed = 0

    async def ensure_indexes(self) -> None:
        type(self).indexed += 1


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What the worker did: the task it dispatched with its payload, and how many times it swept."""
    seen: dict[str, Any] = {"dispatched": [], "sweeps": 0, "closed": 0}

    async def dispatch(name: str, payload: dict[str, object]) -> None:
        if name == "no.such.task":
            raise work.UnknownTaskError(name)
        seen["dispatched"].append((name, payload))

    async def run_sweepers() -> None:
        seen["sweeps"] += 1

    async def close_clients() -> None:
        seen["closed"] += 1

    _Store.indexed = 0
    monkeypatch.setattr(worker, "Store", _Store)
    monkeypatch.setattr(worker, "get_files", object)
    monkeypatch.setattr(worker, "close_clients", close_clients)
    monkeypatch.setattr(work, "dispatch", dispatch)
    monkeypatch.setattr(work, "run_sweepers", run_sweepers)
    return seen


def test_a_named_task_is_dispatched_with_its_payload(ran: dict[str, Any]):
    assert worker.main(["--task", "research.run", "--payload", '{"job_id": "job_1"}']) == 0
    assert ran["dispatched"] == [("research.run", {"job_id": "job_1"})]
    assert ran["sweeps"] == 0
    # Indexes first (the database may be new), and the clients closed afterwards on the same loop.
    assert _Store.indexed == 1
    assert ran["closed"] == 1


def test_sweep_runs_the_sweepers_and_no_task(ran: dict[str, Any]):
    assert worker.main(["--sweep"]) == 0
    assert ran["sweeps"] == 1
    assert ran["dispatched"] == []


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--task", "research.run", "--sweep"],
        ["--task", "research.run", "--payload", "{not json"],
        ["--task", "research.run", "--payload", "[1, 2]"],
        ["--task", "no.such.task"],
    ],
    ids=["nothing", "both", "malformed-payload", "payload-not-an-object", "unknown-task"],
)
def test_a_wrong_invocation_is_a_usage_error(ran: dict[str, Any], argv: list[str]):
    with pytest.raises(SystemExit) as exit_info:
        worker.main(argv)
    assert exit_info.value.code == 2
    assert ran["dispatched"] == []
    assert ran["sweeps"] == 0
