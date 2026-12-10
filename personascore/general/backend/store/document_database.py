# pyright: strict
"""Transactional document operations shared by the filesystem and SQL repositories."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from contextlib import AbstractContextManager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, TypedDict, Unpack, runtime_checkable
from uuid import uuid4

from pymongo.errors import DuplicateKeyError

from personascore.general.backend.store import document_query as query
from personascore.general.backend.store.document_types import Doc

type Records = dict[str, Doc]
type Collections = MutableMapping[str, Records]
INDEXES = "__personascore_indexes"


@runtime_checkable
class IndexedRead(Protocol):
    """An engine that can use scoped indexes to narrow candidate records."""

    def select_candidates(self, name: str, where: Doc) -> Records:
        """Read candidate records within the transaction."""
        ...


class Engine(Protocol):
    """A durable, serializable transaction shared by every process accessing an installation."""

    def transaction(self) -> AbstractContextManager[Collections]:
        """Commit on success and roll back on exception."""
        ...


class DocumentDatabase:
    """Repository connection with durable constraints and thread-isolated blocking I/O."""

    def __init__(self, engine: Engine, name: str) -> None:
        self.engine = engine
        self.name = name
        self._transaction: ContextVar[Collections | None] = ContextVar("repository_transaction", default=None)

    def __getitem__(self, name: str) -> Collection:
        return Collection(self, name)

    async def transaction[T](self, action: Callable[[], Awaitable[T]]) -> T:
        """Keep all repository calls in this task on one worker thread and transaction."""

        async def invoke() -> T:
            with self.engine.transaction() as state:
                token = self._transaction.set(state)
                try:
                    return await action()
                finally:
                    self._transaction.reset(token)

        return await asyncio.to_thread(lambda: asyncio.run(invoke()))

    async def run[T](self, action: Callable[[Collections], T], session: object | None = None) -> T:
        """Run one operation or join this database's current transaction."""
        if session is not None:
            raise ValueError("Native driver session passed to a different storage engine.")
        if (state := self._transaction.get()) is not None:
            return action(state)

        def execute() -> T:
            with self.engine.transaction() as state:
                return action(state)

        return await asyncio.to_thread(execute)

    async def ping(self) -> None:
        """Verify the configured backend opens and can read its schema."""
        await self.run(lambda state: state.get(INDEXES))

    async def clear(self) -> None:
        """Remove only records managed by this installation."""
        await self.run(lambda state: state.clear())


class Cursor:
    """Execute a repository read when the caller iterates or requests its rows."""

    def __init__(self, read: Callable[[], Awaitable[list[Doc]]], projection: Doc | None = None) -> None:
        self.read = read
        self.projection = projection
        self.order: list[tuple[str, int]] = []
        self.maximum = 0

    def sort(self, keys: str | list[tuple[str, int]], direction: int = 1) -> Cursor:
        """Select the deterministic ordering specified by the repository."""
        self.order = [(keys, direction)] if isinstance(keys, str) else keys
        return self

    def limit(self, count: int) -> Cursor:
        """Bound the returned rows after sorting."""
        self.maximum = count
        return self

    async def to_list(self) -> list[Doc]:
        """Return an isolated, projected result."""
        rows = query.ordered(await self.read(), self.order)
        return [query.project(row, self.projection) for row in rows[: self.maximum or None]]

    async def __aiter__(self) -> AsyncIterator[Doc]:
        for row in await self.to_list():
            yield row


@dataclass
class Write:
    """Counts and record images for a conditional write."""

    matched_count: int = 0
    modified_count: int = 0
    deleted_count: int = 0
    before: Doc | None = None
    after: Doc | None = None


def _unique(rows: Records, doc: Doc, indexes: Doc, replacing: str | None) -> None:
    for index in indexes.values():
        predicate = index.get("partialFilterExpression", {})
        if not index.get("unique") or not query.matches(doc, predicate):
            continue
        keys = [key for key, _ in index["key"]]
        for key, other in rows.items():
            if (
                key != replacing
                and query.matches(other, predicate)
                and all(query.field(doc, name) == query.field(other, name) for name in keys)
            ):
                raise DuplicateKeyError(f"Duplicate repository key {keys}.")


def _publish(rows: Records, doc: Doc, indexes: Doc, replacing: str | None = None) -> None:
    key = str(doc.setdefault("_id", uuid4().hex))
    if replacing is None and key in rows:
        raise DuplicateKeyError("Duplicate record identifier.")
    if replacing is not None and key != replacing:
        raise ValueError("A record identifier cannot change.")
    _unique(rows, doc, indexes, replacing)
    rows[key] = doc


def _expire(rows: Records, indexes: Doc) -> None:
    for index in indexes.values():
        if "expireAfterSeconds" in index:
            key = index["key"][0][0]
            cutoff = datetime.now(UTC) - timedelta(seconds=index["expireAfterSeconds"])
            for record_id in list(rows):
                stamp = query.field(rows[record_id], key)
                if isinstance(stamp, datetime) and stamp <= cutoff:
                    del rows[record_id]


class WriteOptions(TypedDict, total=False):
    """Optional arguments to a conditional update."""

    upsert: bool
    session: object | None


class IndexOptions(TypedDict, total=False):
    """Durable options on a repository index declaration."""

    unique: bool
    partialFilterExpression: Doc
    expireAfterSeconds: int
    name: str


class Collection:
    """Read and mutate one collection under the selected backend's transaction."""

    def __init__(self, database: DocumentDatabase, name: str) -> None:
        self.database = database
        self.name = name

    def _operate[T](self, action: Callable[[Records, Doc], T], session: object | None = None) -> Awaitable[T]:
        def execute(state: Collections) -> T:
            rows = state.setdefault(self.name, {})
            indexes = state.get(INDEXES, {}).get(self.name, {})
            _expire(rows, indexes)
            return action(rows, indexes)

        return self.database.run(execute, session)

    async def index_information(self) -> Doc:
        """Read the persistent constraints for this collection."""
        indexes = await self.database.run(lambda state: deepcopy(state.get(INDEXES, {}).get(self.name, {})))
        for spec in indexes.values():
            spec["key"] = [tuple(pair) for pair in spec["key"]]
        return indexes

    async def create_index(self, keys: str | list[tuple[str, int]], **options: Unpack[IndexOptions]) -> str:
        """Persist schema constraints so other processes enforce them too."""
        fields = [(keys, 1)] if isinstance(keys, str) else keys
        name = options.get("name") or "_".join(f"{key}_{direction}" for key, direction in fields)
        spec = {"key": [list(pair) for pair in fields], **options}

        def install(state: Collections) -> None:
            indexes = state.setdefault(INDEXES, {}).setdefault(self.name, {})
            if indexes.get(name) == spec:
                return
            # Check existing data as well as future inserts before installing a new constraint.
            rows = state.get(self.name, {})
            for identifier, row in rows.items():
                _unique(rows, row, {name: spec}, identifier)
            indexes[name] = spec

        await self.database.run(install)
        return name

    def _read[T](self, where: Doc, read: Callable[[Records], T], session: object | None = None) -> Awaitable[T]:
        def execute(state: Collections) -> T:
            indexes = state.get(INDEXES, {}).get(self.name, {})
            if any("expireAfterSeconds" in spec for spec in indexes.values()):
                rows = state.get(self.name, {})
                _expire(rows, indexes)
            elif isinstance(state, IndexedRead):
                rows = state.select_candidates(self.name, where)
            else:
                rows = state.get(self.name, {})
            return read(rows)

        return self.database.run(execute, session)

    def find(self, where: Doc | None = None, projection: Doc | None = None, *, session: object | None = None) -> Cursor:
        """Select visible records matching the repository filter."""
        return Cursor(
            lambda: self._read(
                where or {}, lambda rows: [row for row in rows.values() if query.matches(row, where or {})], session
            ),
            projection,
        )

    async def find_one(
        self,
        where: Doc,
        projection: Doc | None = None,
        *,
        sort: list[tuple[str, int]] | None = None,
        session: object | None = None,
    ) -> Doc | None:
        """Read the first matching record in the requested order."""
        rows = await self.find(where, projection, session=session).sort(sort or []).limit(1).to_list()
        return rows[0] if rows else None

    async def distinct(self, key: str, where: Doc, *, session: object | None = None) -> list[Any]:
        """Read the distinct field values in the selected records."""
        return list(dict.fromkeys(query.field(row, key) for row in await self.find(where, session=session).to_list()))

    async def count_documents(self, where: Doc, *, session: object | None = None) -> int:
        """Count records matching the full filter."""
        return await self._read(where, lambda rows: sum(query.matches(row, where) for row in rows.values()), session)

    async def insert_one(self, doc: Doc) -> None:
        """Insert a new record and enforce its unique keys."""
        await self._operate(lambda rows, indexes: _publish(rows, deepcopy(doc), indexes))

    async def insert_many(self, documents: list[Doc]) -> None:
        """Publish a batch under the same collection constraints as individual inserts."""

        def insert(rows: Records, indexes: Doc) -> None:
            for document in documents:
                _publish(rows, deepcopy(document), indexes)

        await self._operate(insert)

    async def _write(
        self,
        where: Doc,
        change: Doc | list[Doc] | None,
        *,
        many: bool = False,
        upsert: bool = False,
        replace: bool = False,
        session: object | None = None,
    ) -> Write:
        def apply(rows: Records, indexes: Doc) -> Write:
            result = Write()
            for key in list(rows):
                row = rows[key]
                if not query.matches(row, where):
                    continue
                # Keep independent images: callers can request the document before or after this operation.
                result.before = deepcopy(row)
                result.matched_count += 1
                if change is None:
                    del rows[key]
                    result.deleted_count += 1
                else:
                    doc = (
                        deepcopy(change)
                        if replace and isinstance(change, dict)
                        else query.changed(row, change, inserting=False)
                    )
                    # Replacements inherit the stored ID; updates must keep the original identity.
                    doc.setdefault("_id", key)
                    _publish(rows, doc, indexes, key)
                    result.after = deepcopy(doc)
                    result.modified_count += int(row != doc)
                if not many:
                    break
            # An upsert seeds equality fields only. A failed ownership predicate must never overwrite its winner.
            if upsert and not result.matched_count and change is not None:
                seed = {
                    key: value for key, value in where.items() if not key.startswith("$") and not isinstance(value, dict)
                }
                doc = (
                    deepcopy(change) if replace and isinstance(change, dict) else query.changed(seed, change, inserting=True)
                )
                _publish(rows, doc, indexes)
                result.after = deepcopy(doc)
            return result

        return await self._operate(apply, session)

    async def update_one(self, where: Doc, change: Doc | list[Doc], **options: Unpack[WriteOptions]) -> Write:
        """Update the first match."""
        return await self._write(where, change, **options)

    async def update_many(self, where: Doc, change: Doc) -> Write:
        """Update all matching records together."""
        return await self._write(where, change, many=True)

    async def replace_one(self, where: Doc, doc: Doc, **options: Unpack[WriteOptions]) -> Write:
        """Replace the matching record in the caller's transaction."""
        return await self._write(where, doc, replace=True, **options)

    async def delete_one(self, where: Doc, **options: Unpack[WriteOptions]) -> Write:
        """Remove the first match."""
        return await self._write(where, None, **options)

    async def delete_many(self, where: Doc, **options: Unpack[WriteOptions]) -> Write:
        """Remove all matches."""
        return await self._write(where, None, many=True, **options)

    async def find_one_and_update(
        self, where: Doc, change: Doc | list[Doc], *, return_document: bool = False, **options: Unpack[WriteOptions]
    ) -> Doc | None:
        """Conditionally update and read the before or after image atomically."""
        result = await self._write(where, change, **options)
        return result.after if return_document else result.before

    async def find_one_and_delete(self, where: Doc) -> Doc | None:
        """Consume a matching record exactly once."""
        return (await self._write(where, None)).before

    async def aggregate(self, stages: list[Doc]) -> Cursor:
        """Evaluate an aggregation over one consistent collection snapshot."""
        where: Doc = stages[0].get("$match", {}) if stages else {}
        return Cursor(lambda: self._read(where, lambda rows: query.aggregate(list(rows.values()), stages)))
