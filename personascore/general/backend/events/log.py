# pyright: strict
"""The per-project event log: small "this changed" notices that tell browsers what to refetch.

An event never carries project data. It names the project, a sequence number and the topics that
changed (run progress, documents, evidence, analysis). Browsers refetch those through the
normal API, so every permission check stays in one place and a late, repeated or reordered
event can never put stale data on screen.

Writers: the pipeline (through `ProjectEvents`, which coalesces bursts) and the API routes that
change a project. Readers: `EventHub` (one per web instance) and the stream's replay on reconnect.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Iterable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import AfterValidator, Field
from pymongo import ASCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import OperationFailure

from personascore.ontology.backend import now
from personascore.ontology.backend.ids import ProjectId
from personascore.ontology.backend.stored import StoredDocument, StoredId

if TYPE_CHECKING:
    from personascore.general.backend.store.database_types import Db

log = logging.getLogger(__name__)

EVENTS = "events"
# The per-project counters live in their own collection, not as max(seq) over `events`, so a number is never reused
# after old events expire and two writers can't read the same maximum and collide.
SEQS = "event_seqs"
# How long events are kept for replay. A browser that comes back after its events expired gets a reset (a full
# refetch) instead, so nothing is lost by expiring them; see `project_events` in api/events.py.
RETAIN = timedelta(days=2)

# What a browser should refetch when a collection changes. Collections not listed (users,
# llm_calls) never reach a browser. Most of these collections arrive with later modules; the topics are fixed
# now so the web app's live-update code has one vocabulary from the start.
TOPIC_OF = {
    "projects": "project",
    "jobs": "jobs",
    "personas": "personas",
    "persona_research_reports": "personas",
    "persona_suggestion_sets": "personas",
    "sources": "personas",
    "scoring_evidence": "scoring_evidence",
    "scorecards": "scorecards",
    "scorecard_evaluations": "score_runs",
    "score_runs": "score_runs",
    "content_optimizations": "content_optimizations",
    "optimization_candidates": "content_optimizations",
}
TOPICS = frozenset(TOPIC_OF.values())

EventDoc = dict[str, Any]
"""An event as stored and as streams pass it on: `project_id`, `seq`, `topics` (and `_id`, `at` in the log)."""


def _known_topics(topics: list[str]) -> list[str]:
    unknown = sorted(set(topics) - TOPICS)
    if unknown:
        raise ValueError(f"unknown topics {unknown}; known: {sorted(TOPICS)}")
    return topics


class Event(StoredDocument):
    """One "this changed" notice in a project's log. Carries no project data, only what to refetch (module docstring)."""

    id: StoredId = Field(description="`<project id>:<seq>`, unique, so a sequence number is written once.")
    project_id: ProjectId = Field(description="The project that changed.")
    seq: int = Field(ge=1, description="Position in the project's log, from 1; browsers resume from the last one seen.")
    topics: Annotated[list[str], AfterValidator(_known_topics)] = Field(
        description="Browser invalidation topics, serialized in sorted order."
    )
    at: datetime = Field(description="When the change was recorded (UTC); the log keeps two days.")


class EventCounter(StoredDocument):
    """A project's last event sequence number, in `event_seqs`. `_id` is the project id."""

    seq: int = Field(default=0, ge=0, description="The last sequence number handed out; 0 before the first event.")


async def ensure_indexes(db: Db) -> None:
    """Create the event log's indexes (called from `Store.ensure_indexes`)."""
    # (project_id, seq) serves `since` and the replay, and its uniqueness turns any duplicate sequence number into an
    # error instead of a silently repeated event.
    await db[EVENTS].create_index([("project_id", ASCENDING), ("seq", ASCENDING)], unique=True)
    # A TTL index: MongoDB's background monitor deletes events once `at` is older than RETAIN. It runs about once a
    # minute, so expiry is approximate (https://www.mongodb.com/docs/manual/core/index-ttl/).
    await db[EVENTS].create_index([("at", ASCENDING)], expireAfterSeconds=int(RETAIN.total_seconds()))


async def append(db: Db, project_id: str, topics: Iterable[str]) -> EventDoc:
    """Record that these topics changed in a project. Returns the event."""
    # Unknown topics are dropped and the rest sorted, so an event's topics are a stable, browser-known set.
    names = sorted({t for t in topics if t in TOPICS})
    # An event with no topic would make browsers refetch nothing, so it is a caller bug worth raising.
    if not names:
        raise ValueError(f"no known topics in {topics!r}")
    # Atomic increment-and-read: concurrent writers (the pipeline and an API route) each get a distinct number.
    # The upsert creates the counter on a project's first event, starting it at 1.
    counter = await db[SEQS].find_one_and_update(
        {"_id": project_id}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER
    )
    seq = EventCounter.model_validate(counter).seq
    # A readable, deterministic _id. The counter is bumped before the insert, so a failed insert skips a number.
    # That is harmless: a notice only says what to refetch, and a replay that would start in a gap sends a reset.
    event = Event(id=f"{project_id}:{seq}", project_id=project_id, seq=seq, topics=names, at=now()).to_record()
    await db[EVENTS].insert_one(event)
    return event


async def latest_seq(db: Db, project_id: str) -> int:
    """The project's latest sequence number, or 0 for a project that has never had an event."""
    doc = await db[SEQS].find_one({"_id": project_id})
    return EventCounter.model_validate(doc).seq if doc else 0


async def since(db: Db, project_id: str, after: int, limit: int) -> list[EventDoc]:
    """Events after `after`, oldest first, at most `limit`."""
    cursor = db[EVENTS].find({"project_id": project_id, "seq": {"$gt": after}}).sort("seq", ASCENDING).limit(limit)
    return await cursor.to_list()


class EventLog:
    """Repository for the event log. Reached as `store.events`, so callers never need the database handle."""

    def __init__(self, db: Db) -> None:
        self._db = db

    async def ensure_indexes(self) -> None:
        """Create the log's indexes, including the one that expires old events."""
        await ensure_indexes(self._db)

    async def append(self, project_id: str, topics: Iterable[str]) -> EventDoc:
        """Record that these topics changed in a project. Returns the event."""
        return await append(self._db, project_id, topics)

    async def latest_seq(self, project_id: str) -> int:
        """The project's newest event sequence number; 0 when it has none."""
        return await latest_seq(self._db, project_id)

    async def since(self, project_id: str, after: int, limit: int) -> list[EventDoc]:
        """The project's events after `after`, oldest first, at most `limit`."""
        return await since(self._db, project_id, after, limit)

    async def changes(self) -> AsyncIterator[EventDoc]:
        """Follow native inserts when available. Exhaustion selects durable polling."""
        if not isinstance(self._db, AsyncDatabase):
            return
        try:
            async with await self._db[EVENTS].watch(
                [{"$match": {"operationType": "insert"}}], max_await_time_ms=1000
            ) as stream:
                # The driver resumes supported transient errors using its last delivered token.
                async for change in stream:
                    yield change["fullDocument"]
        except OperationFailure as error:
            if error.code not in (40573, 40324) and "replica set" not in str(error).lower():
                raise

    async def recent(self, start: datetime, *, page_size: int = 1000) -> AsyncIterator[EventDoc]:
        """Walk every notice since start, including bursts with equal writer timestamps."""
        where: EventDoc = {"at": {"$gte": start}}
        while True:
            page = await self._db[EVENTS].find(where).sort([("at", 1), ("_id", 1)]).limit(page_size).to_list()
            for row in page:
                yield row
            if len(page) < page_size:
                return
            last = page[-1]
            where = {"$or": [{"at": {"$gt": last["at"]}}, {"at": last["at"], "_id": {"$gt": last["_id"]}}]}

    def for_project(self, project_id: str, interval: float = 0.5) -> ProjectEvents:
        """A coalescing writer for one project's events (see ProjectEvents)."""
        return ProjectEvents(self._db, project_id, interval)


class ProjectEvents:
    """Coalesces a project's changes into at most one event per `interval` seconds.

    The pipeline writes thousands of records per run. A browser only needs to know, about
    twice a second, which kinds of thing changed. `touch` is cheap and synchronous (it is called
    after every store write); a timer on the event loop writes the pending topics as one event.
    `flush` writes them now (stage ends); `aclose` flushes and waits for any write in flight.
    Use from inside a running event loop.
    """

    def __init__(self, db: Db, project_id: str, interval: float = 0.5) -> None:
        self.db, self.project_id, self.interval = db, project_id, interval
        self._pending: set[str] = set()
        self._timer: asyncio.TimerHandle | None = None
        self._writes: set[asyncio.Task[None]] = set()
        self._last = 0.0

    def touch(self, *topics: str) -> None:
        """Note that these topics changed. Schedules a write unless one is already scheduled."""
        self._pending.update(t for t in topics if t in TOPICS)
        if not self._pending or self._timer is not None:
            return
        # Write as soon as `interval` has passed since the last write: immediately after a quiet spell, otherwise at
        # the end of the window, so a burst of writes becomes one event.
        delay = max(0.0, self._last + self.interval - time.monotonic())
        self._timer = asyncio.get_running_loop().call_later(delay, self._flush_later)

    def touch_collection(self, collection: str) -> None:
        """`touch` the topic for a collection the store just wrote, if browsers care about it (see TOPIC_OF)."""
        topic = TOPIC_OF.get(collection)
        if topic:
            self.touch(topic)

    def _flush_later(self) -> None:
        """Timer callback: call_later can only run plain functions, so start the async flush as a task."""
        self._timer = None
        task = asyncio.create_task(self.flush())
        # Keep a reference until it finishes: the event loop holds tasks only weakly, so an unreferenced task can be
        # garbage-collected mid-write (https://docs.python.org/3/library/asyncio-task.html#asyncio.create_task).
        self._writes.add(task)
        task.add_done_callback(self._writes.discard)

    async def flush(self) -> None:
        """Write the pending topics as one event now, cancelling the scheduled write."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        # Swap the set out before awaiting, so topics touched during the write go into the next event, not this one.
        topics, self._pending = self._pending, set()
        self._last = time.monotonic()
        if topics:
            try:
                await append(self.db, self.project_id, topics)
            except Exception:  # a lost notice only delays the screen; never fail the run for it
                log.exception("could not record events for %s", self.project_id)

    async def aclose(self) -> None:
        """Flush, then wait for timer-started writes still in flight, so the run's last notice is not lost."""
        await self.flush()
        if self._writes:
            await asyncio.gather(*self._writes, return_exceptions=True)
