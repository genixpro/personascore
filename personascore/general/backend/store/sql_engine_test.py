"""Real SQL engines persist complete document transactions across independent clients."""

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from bson import ObjectId

from personascore.general.backend.store.sql_engine import PostgreSQLEngine, SQLiteEngine

pytestmark = pytest.mark.component


@pytest.fixture(params=["sqlite", pytest.param("postgresql", marks=[pytest.mark.network, pytest.mark.postgresql])])
def engine_factory(request: pytest.FixtureRequest, tmp_path: Path):
    """Give each test an empty, isolated database or PostgreSQL schema."""
    if request.param == "sqlite":
        yield lambda: SQLiteEngine(tmp_path / "install" / "data.sqlite3")
        return
    dsn = os.environ.get("PSCORE_TEST_POSTGRESQL_URL")
    if not dsn:
        pytest.skip("Set PSCORE_TEST_POSTGRESQL_URL to run against real PostgreSQL.")
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    schema = f"personascore_test_{uuid4().hex}"
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            yield lambda: PostgreSQLEngine(make_conninfo(dsn, options=f"-c search_path={schema}"))
        finally:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_reopened_installation_reads_only_committed_changes(engine_factory):
    """A failed transaction rolls back nested updates and deletions across multiple collections."""
    document = {"_id": "one", "date": datetime(2026, 12, 1, tzinfo=UTC), "nested": {"object": ObjectId()}, "pdf": b"%PDF"}
    with engine_factory().transaction() as records:
        records.setdefault("projects", {})["one"] = document
        records["receipts"] = {"other": {"_id": "other", "paid": True}}

    def interrupted_edit():
        with engine_factory().transaction() as records:
            records["projects"]["one"]["nested"].clear()
            del records["receipts"]
            raise ValueError("roll back")

    with pytest.raises(ValueError, match="roll back"):
        interrupted_edit()
    with engine_factory().transaction() as records:
        assert set(records) == {"projects", "receipts"}
        assert records["projects"]["one"] == document
        assert records["receipts"]["other"]["paid"]
        records["projects"]["one"]["nested"] = {"edited": True}
        del records["receipts"]
    with engine_factory().transaction() as records:
        assert set(records) == {"projects"}
        assert records["projects"]["one"]["nested"] == {"edited": True}


def test_old_sql_schema_requires_a_fresh_store(tmp_path: Path):
    import sqlite3
    from contextlib import closing

    path = tmp_path / "previous.sqlite3"
    with closing(sqlite3.connect(path)) as previous:
        previous.execute("CREATE TABLE pscore_schema (version INTEGER PRIMARY KEY)")
        previous.execute("INSERT INTO pscore_schema (version) VALUES (1)")
        previous.commit()
    with pytest.raises(ValueError, match="fresh record store"), SQLiteEngine(path).transaction():
        pass


def _increment(engine):
    with engine.transaction() as records:
        counter = records.setdefault("counters", {}).setdefault("id", {"_id": "id", "value": 0})
        counter["value"] += 1


@pytest.mark.subprocess
def test_independent_clients_serialize_read_modify_write(engine_factory):
    """Competing processes opening the same installation never lose an increment."""
    with ProcessPoolExecutor(max_workers=4, mp_context=multiprocessing.get_context("spawn")) as pool:
        list(pool.map(_increment, [engine_factory() for _ in range(12)]))
    with engine_factory().transaction() as records:
        assert records["counters"]["id"]["value"] == 12


def test_scoped_query_reads_only_rows_from_its_scope(engine_factory):
    """The SQL scope index narrows raw records before the common repository predicate runs."""
    with engine_factory().transaction() as records:
        records["projects"] = {
            key: {"_id": key, "workspace_id": workspace, "project_id": project}
            for key, workspace, project in [("one", "org1", "p1"), ("two", "org1", "p2"), ("three", "org2", "p1")]
        }
    with engine_factory().transaction() as records:
        assert set(records.select_candidates("projects", {"workspace_id": "org1", "project_id": "p1"})) == {"one"}
        assert set(records.select_candidates("projects", {"_id": "two"})) == {"two"}
        assert records.select_candidates("projects", {"_id": "one", "workspace_id": "org2"}) == {}


def test_postgres_startup_errors_hide_credentials(monkeypatch: pytest.MonkeyPatch):
    """Operator-facing connection errors identify the setting without revealing the DSN."""
    import psycopg

    def fail(*args, **kwargs):
        raise psycopg.OperationalError("unusable password private-value")

    monkeypatch.setattr(psycopg, "connect", fail)
    with pytest.raises(OSError, match="POSTGRESQL_URL") as error:
        PostgreSQLEngine("postgresql://postgres:private-value@localhost/db").connect()
    assert "private-value" not in str(error.value)


def test_sqlite_first_open_waits_for_a_competing_writer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Enabling WAL on an existing database survives a writer finishing a transaction."""
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    from threading import Event

    attempted = Event()
    path = tmp_path / "existing.sqlite3"
    connect = sqlite3.connect

    def observed_connect(*args, **kwargs):
        connection = connect(*args, **kwargs)
        connection.set_trace_callback(lambda sql: attempted.set() if sql == "PRAGMA journal_mode=WAL" else None)
        return connection

    with closing(connect(path)) as first, ThreadPoolExecutor(max_workers=1) as worker:
        first.execute("CREATE TABLE other_data (id INTEGER)")
        first.execute("INSERT INTO other_data VALUES (1)")
        monkeypatch.setattr(sqlite3, "connect", observed_connect)
        future = worker.submit(_increment, SQLiteEngine(path))
        assert attempted.wait(timeout=5)
        first.commit()
        future.result(timeout=10)
    with SQLiteEngine(path).transaction() as records:
        assert records["counters"]["id"]["value"] == 1


def test_sqlite_startup_names_the_invalid_path_setting(tmp_path: Path):
    """A directory supplied as the database filename yields an actionable startup error."""
    with pytest.raises(OSError, match="SQLITE_PATH"):
        SQLiteEngine(tmp_path).connect()


def _hold_uncommitted_write(engine, ready):
    with engine.transaction() as records:
        records["jobs"] = {"job": {"_id": "job", "status": "claimed"}}
        records["wallet"] = {"workspace": {"_id": "workspace", "balance": 0}}
        ready.send("uncommitted")
        ready.recv()


@pytest.mark.subprocess
def test_killed_writer_releases_its_lock_without_partial_data(engine_factory):
    """A fresh process can continue from the last committed state after a writer is killed."""
    engine = engine_factory()
    with engine.transaction() as records:
        records["wallet"] = {"workspace": {"_id": "workspace", "balance": 2}}
    context = multiprocessing.get_context("spawn")
    parent, child = context.Pipe()
    with parent, child:
        process = context.Process(target=_hold_uncommitted_write, args=(engine_factory(), child))
        process.start()
        try:
            assert parent.poll(30)
            assert parent.recv() == "uncommitted"
        finally:
            process.kill()
            process.join(timeout=10)
            process.close()
    with engine_factory().transaction() as records:
        assert "jobs" not in records
        assert records["wallet"]["workspace"]["balance"] == 2


@pytest.mark.network
@pytest.mark.postgresql
def test_postgres_unwritable_schema_is_an_actionable_readiness_error():
    """A reachable server without a writable schema reports the PostgreSQL configuration issue."""
    from psycopg.conninfo import make_conninfo

    dsn = os.environ.get("PSCORE_TEST_POSTGRESQL_URL")
    if not dsn:
        pytest.skip("Set PSCORE_TEST_POSTGRESQL_URL to run against real PostgreSQL.")
    engine = PostgreSQLEngine(make_conninfo(dsn, options=f"-c search_path=missing_{uuid4().hex}"))
    with pytest.raises(OSError, match="schema"), engine.transaction():
        pytest.fail("The database has no accessible schema.")
