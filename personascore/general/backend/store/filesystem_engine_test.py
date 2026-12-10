"""Transactions persist validated records and survive independent writers and interruptions."""

import multiprocessing
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bson import ObjectId

from personascore.general.backend.store.filesystem_engine import FilesystemEngine

pytestmark = [pytest.mark.component]


def test_round_trip_and_rollback(tmp_path: Path):
    """A failed edit leaves both collections in their last committed state."""
    record = {
        "_id": "one",
        "created": datetime(2026, 1, 2, tzinfo=UTC),
        "source": ObjectId(),
        "binary": b"sample",
        "metadata": {"$date": "ordinary data", "~tag": [1, 2]},
    }
    with FilesystemEngine(tmp_path).transaction() as data:
        data["records"] = {"one": record}

    def abort_transaction():
        with FilesystemEngine(tmp_path).transaction() as data:
            assert data["records"]["one"] == record
            del data["records"]
            data["other"] = {}
            raise ValueError("abort")

    with pytest.raises(ValueError, match="abort"):
        abort_transaction()
    with FilesystemEngine(tmp_path).transaction() as data:
        assert data == {"records": {"one": record}}


def _increment(root: Path, count: int) -> None:
    engine = FilesystemEngine(root)
    for _ in range(count):
        with engine.transaction() as data:
            counter = data.setdefault("counters", {}).setdefault("one", {"value": 0})
            counter["value"] += 1


def _interrupt(root: Path) -> None:
    with FilesystemEngine(root).transaction() as data:
        data.clear()
        os._exit(27)


@pytest.mark.subprocess
def test_multiple_processes_and_abandoned_transaction(tmp_path: Path):
    """Independent writers serialize; an exiting process releases its uncommitted transaction."""
    spawn = multiprocessing.get_context("spawn")
    writers = [spawn.Process(target=_increment, args=(tmp_path, 12)) for _ in range(2)]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join(20)
        assert writer.exitcode == 0
    interrupted = spawn.Process(target=_interrupt, args=(tmp_path,))
    interrupted.start()
    interrupted.join(20)
    assert interrupted.exitcode == 27
    with FilesystemEngine(tmp_path).transaction() as data:
        assert data["counters"]["one"]["value"] == 24


@pytest.mark.parametrize(
    "content", ['{"version":2,"collections":{}}', '{"version":1,"collections":[]}', "damaged", '{"collections":{}}']
)
def test_unrecognized_snapshot_is_preserved(tmp_path: Path, content: str):
    """Refuse to initialize over a damaged or newer installation."""
    snapshot = tmp_path / "records.json"
    snapshot.write_text(content)
    with pytest.raises(ValueError, match=r"records\.json"), FilesystemEngine(tmp_path).transaction():
        pytest.fail("opened an invalid installation")
    assert snapshot.read_text() == content
