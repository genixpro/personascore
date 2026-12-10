# pyright: strict
"""SQL storage of validated repository documents, with one atomic unit of work per transaction."""

from __future__ import annotations

import sqlite3
import time
from abc import ABC, abstractmethod
from collections.abc import Generator, Iterator, MutableMapping, Sequence
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, LiteralString

import psycopg
from bson import BSON
from bson.codec_options import CodecOptions

type Document = dict[str, Any]
type Collection = dict[str, Document]
type Connection = sqlite3.Connection | psycopg.Connection[tuple[Any, ...]]
_CODEC: CodecOptions[Document] = CodecOptions(tz_aware=True)


class _Transaction(MutableMapping[str, Collection]):
    """Load collections on first use and persist only documents changed in this transaction."""

    def __init__(self, connection: Connection) -> None:
        self.connection = connection
        self.names = {name for (name,) in self.query("SELECT name FROM pscore_collections")}
        self.original_names = self.names.copy()
        self.loaded: dict[str, Collection] = {}
        self.original: dict[str, dict[str, bytes]] = {}

    def query(self, statement: LiteralString, parameters: Sequence[object] = ()) -> list[tuple[Any, ...]]:
        """Bind values using the driver's parameter style; SQL strings are internal constants."""
        if isinstance(self.connection, sqlite3.Connection):
            with closing(self.connection.execute(statement.replace("%s", "?"), parameters)) as cursor:
                return cursor.fetchall()
        with self.connection.cursor() as cursor:
            cursor.execute(statement, parameters)
            return cursor.fetchall() if cursor.description else []

    def __getitem__(self, name: str) -> Collection:
        if name not in self.names:
            raise KeyError(name)
        if name not in self.loaded:
            rows = self.query("SELECT id, document FROM pscore_records WHERE collection = %s", (name,))
            self.original[name] = {key: bytes(data) for key, data in rows}
            self.loaded[name] = {key: BSON(data).decode(_CODEC) for key, data in self.original[name].items()}
        return self.loaded[name]

    def select_candidates(self, name: str, where: Document) -> Collection:
        """Read only records from the requested scope; the caller evaluates the remaining predicate."""
        if name in self.loaded or name not in self.names:
            return self.loaded.get(name, {})
        predicates: dict[str, LiteralString] = {
            "_id": " AND id = %s",
            "workspace_id": " AND workspace_id = %s",
            "project_id": " AND project_id = %s",
        }
        statement: LiteralString = "SELECT id, document FROM pscore_records WHERE collection = %s"
        # Only top-level string equality on these fields is guaranteed to match their indexed SQL representation.
        parameters = [name]
        for field, predicate in predicates.items():
            if isinstance(value := where.get(field), str):
                statement += predicate
                parameters.append(value)
        rows = self.query(statement, parameters)
        return {key: BSON(data).decode(_CODEC) for key, data in rows}

    def __setitem__(self, name: str, value: Collection) -> None:
        if name in self.names:
            self[name]  # Load the original document bytes before replacing the collection.
        self.names.add(name)
        self.loaded[name] = value

    def __delitem__(self, name: str) -> None:
        self[name]
        self.names.remove(name)
        del self.loaded[name]

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(self.names))

    def __len__(self) -> int:
        return len(self.names)

    def flush(self) -> None:
        """Apply the transaction's complete changes before releasing the database lock."""
        for name in self.original_names - self.names:
            self.query("DELETE FROM pscore_collections WHERE name = %s", (name,))
        for name in self.names - self.original_names:
            self.query("INSERT INTO pscore_collections (name) VALUES (%s)", (name,))
        # Nested dict edits bypass __setitem__, so compare the encoded record to the bytes read at transaction start.
        for name, collection in self.loaded.items():
            original = self.original.get(name, {})
            for key in original.keys() - collection.keys():
                self.query("DELETE FROM pscore_records WHERE collection = %s AND id = %s", (name, key))
            for key, document in collection.items():
                data = BSON.encode(document, codec_options=_CODEC)
                if original.get(key) != data:
                    self.query(
                        "INSERT INTO pscore_records (collection, id, document, workspace_id, project_id) "
                        "VALUES (%s, %s, %s, %s, %s) "
                        "ON CONFLICT (collection, id) DO UPDATE SET document = excluded.document, "
                        "workspace_id = excluded.workspace_id, project_id = excluded.project_id",
                        (name, key, data, document.get("workspace_id"), document.get("project_id")),
                    )


class _SQLEngine(ABC):
    """Common schema and transaction lifecycle for SQLite and PostgreSQL installations."""

    def __init__(self) -> None:
        self._initialized = False

    @abstractmethod
    def connect(self) -> Connection:
        """Open a connection and acquire the installation's transaction lock."""

    @contextmanager
    def transaction(self) -> Generator[MutableMapping[str, Collection]]:
        """Commit all repository changes together, or discard them on exception."""
        try:
            with closing(self.connect()) as connection:
                if not self._initialized:
                    _initialize(connection)
                records = _Transaction(connection)
                yield records
                records.flush()
                connection.commit()
                self._initialized = True
        except psycopg.Error as error:
            # SQLSTATE identifies server errors without logging credentials or a row from a failed query.
            reason = error.sqlstate or type(error).__name__
            raise OSError(f"PostgreSQL transaction failed ({reason}). Check schema permissions and connectivity.") from None
        except sqlite3.Error as error:
            reason = getattr(error, "sqlite_errorname", type(error).__name__)
            raise OSError(f"SQLite transaction failed ({reason}). Check disk space and permissions.") from error


def _initialize(connection: Connection) -> None:
    """Create an empty installation or validate its existing schema under the transaction lock."""
    with closing(connection.cursor()) as cursor:
        cursor.execute("CREATE TABLE IF NOT EXISTS pscore_schema (version INTEGER PRIMARY KEY)")
        cursor.execute("SELECT version FROM pscore_schema")
        versions = cursor.fetchall()
        if versions:
            if versions != [(2,)]:
                raise ValueError("Unsupported Persona Score SQL schema version. Configure a fresh record store.")
            return
        # Empty collections survive reopening, and their records disappear together on removal.
        cursor.execute("CREATE TABLE pscore_collections (name TEXT PRIMARY KEY)")
        cursor.execute(
            "CREATE TABLE pscore_records (collection TEXT NOT NULL REFERENCES pscore_collections(name) ON DELETE CASCADE, "
            "id TEXT NOT NULL, document BYTEA NOT NULL, workspace_id TEXT, project_id TEXT, PRIMARY KEY (collection, id))"
        )
        cursor.execute("CREATE INDEX pscore_workspace_project ON pscore_records(collection, workspace_id, project_id, id)")
        cursor.execute("CREATE INDEX pscore_project ON pscore_records(collection, project_id, id)")
        cursor.execute("INSERT INTO pscore_schema (version) VALUES (2)")


_LOCK_TIMEOUT = 15


def _enable_wal(connection: sqlite3.Connection) -> None:
    """Retry the journal-mode transition, for which SQLite can bypass its busy handler."""
    deadline = time.monotonic() + _LOCK_TIMEOUT
    while True:
        try:
            connection.execute("PRAGMA journal_mode=WAL").fetchone()
            return
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode != sqlite3.SQLITE_BUSY or time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


class SQLiteEngine(_SQLEngine):
    """Single-host storage with WAL journaling and bounded waits for concurrent writers."""

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path

    def connect(self) -> sqlite3.Connection:
        """Open an isolated connection; BEGIN IMMEDIATE serializes read-modify-write operations."""
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=_LOCK_TIMEOUT)
        except (OSError, sqlite3.Error) as error:
            raise OSError(f"Cannot open SQLITE_PATH {self.path}. Check the path and its permissions.") from error
        # Journal mode persists across connections; foreign-key enforcement is per connection.
        try:
            if not self._initialized:
                _enable_wal(connection)
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as error:
            # The transaction context owns only successfully opened connections.
            connection.close()
            raise OSError(f"Cannot acquire SQLite transaction at SQLITE_PATH {self.path}: {error}") from error
        except BaseException:
            connection.close()
            raise
        return connection


class PostgreSQLEngine(_SQLEngine):
    """PostgreSQL storage with a database-managed lock for cross-repository transactions."""

    def __init__(self, url: str) -> None:
        super().__init__()
        self.url = url

    def connect(self) -> psycopg.Connection[tuple[Any, ...]]:
        """Coordinate API, CLI, and worker connections using a schema-scoped transaction lock."""
        try:
            connection = psycopg.connect(self.url, connect_timeout=10)
        except psycopg.Error:
            raise OSError("Cannot connect to PostgreSQL. Check POSTGRESQL_URL and server availability.") from None
        # The server releases this lock even if the client dies halfway through a transaction.
        try:
            connection.execute("SET LOCAL lock_timeout = '15s'")
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('personascore'), hashtext(current_schema()))")
        except BaseException:
            connection.close()
            raise
        return connection
