# pyright: strict
"""One reader of the event log per web instance, fanned out in memory to every open stream.

Browsers never watch the database themselves. Each web instance runs a single watcher task on
its event loop (a MongoDB change stream where the server supports it, otherwise a short polling
loop) and hands each new event to the streams following that project. Database load therefore grows
with the number of web instances, not with the number of open browser tabs.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from pymongo import ASCENDING
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import OperationFailure, PyMongoError

from personascore.general.backend.events.log import EVENTS, EventDoc
from personascore.ontology.backend import now

log = logging.getLogger(__name__)

QUEUE_SIZE = 256  # events waiting for one slow stream before it is told to reset
POLL_INTERVAL = 0.5  # seconds, when change streams are unavailable
POLL_OVERLAP = timedelta(seconds=5)  # re-read this far back to tolerate clock skew between writers
RESET: EventDoc = {"reset": True}  # put on a queue that overflowed: the browser refetches the whole project


class EventHub:
    """Fans the event log out to this instance's open streams: one watcher per process, many subscribers."""

    def __init__(self, db_factory: Callable[[], AsyncDatabase[dict[str, Any]]] | None = None, mode: str = "auto") -> None:
        """`mode`: "auto" tries a change stream and falls back to polling; "poll" never watches.

        `db_factory` gives the database to watch; by default the app's (tests pass their own).
        """
        if db_factory is None:
            from personascore.general.backend.store.store import get_db  # noqa: PLC0415  # store imports events: import late

            db_factory = get_db
        self._db_factory = db_factory
        self._mode = mode
        self._subs: dict[str, set[asyncio.Queue[EventDoc]]] = defaultdict(set)
        self._task: asyncio.Task[None] | None = None
        self.watching = "idle"  # idle | change_stream | poll (for logs and tests)

    # ---- streams ---------------------------------------------------------- #

    def subscribe(self, project_id: str) -> asyncio.Queue[EventDoc]:
        """A new bounded queue that will receive the project's events; the caller must `unsubscribe` it when done."""
        # The watcher starts on the first subscription, not at construction: the hub is built at import time with
        # no running loop, and an instance nobody streams from need not read the log at all.
        self._ensure_started()
        q: asyncio.Queue[EventDoc] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._subs[project_id].add(q)
        return q

    def unsubscribe(self, project_id: str, q: asyncio.Queue[EventDoc]) -> None:
        """Stop delivering to `q`. Safe to call twice."""
        subs = self._subs.get(project_id)
        if subs is not None:
            subs.discard(q)
            # Drop the empty set so a long-lived process doesn't accumulate a key for every project ever watched.
            if not subs:
                self._subs.pop(project_id, None)

    def subscriber_count(self) -> int:
        """How many streams are open on this process, across all projects."""
        return sum(len(s) for s in self._subs.values())

    def publish(self, event: EventDoc) -> None:
        """Hand an event to the streams for its project."""
        for q in list(self._subs.get(event.get("project_id", ""), ())):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                # This stream is far behind. Drop its backlog and tell the browser to refetch.
                while not q.empty():
                    q.get_nowait()
                q.put_nowait(RESET)

    # ---- the watcher task -------------------------------------------------- #

    def _ensure_started(self) -> None:
        """Start the watcher task if it is not running (first subscriber, or after it ended)."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="event-hub")

    async def stop(self) -> None:
        """Cancel the watcher and wait for it to finish (at shutdown, before the database clients close)."""
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        self.watching = "idle"

    async def _run(self) -> None:
        """The watcher: follow the log by change stream or polling, and restart with back-off when it fails."""
        backoff = 1.0
        while True:
            try:
                # Ask the factory each attempt, on this loop, so the client belongs to the loop running the watcher.
                db = self._db_factory()
                if self._mode == "auto" and await self._watch(db):
                    return
                await self._poll(db)
                return
            # Cancellation is how `stop` ends the watcher; it must not be swallowed by the retry below.
            except asyncio.CancelledError:
                raise
            # Any other failure (database down, network) retries with exponential back-off capped at 30 s, so a
            # long outage doesn't spin. Streams stay open meanwhile and just receive nothing.
            except Exception:
                log.exception("event hub watcher failed; retrying in %.0fs", backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30.0)

    async def _watch(self, db: AsyncDatabase[dict[str, Any]]) -> bool:
        """Follow inserts with a change stream. Returns False if the server cannot do that."""
        token = None
        try:
            while True:
                # Only inserts matter: events are written once and never updated; TTL deletions are ignored.
                # `resume_after` restarts after the last event delivered; max_await_time_ms makes `try_next`
                # return every second when idle, so the loop re-checks that the stream is still alive.
                async with await db[EVENTS].watch(
                    [{"$match": {"operationType": "insert"}}], resume_after=token, max_await_time_ms=1000
                ) as stream:
                    self.watching = "change_stream"
                    log.info("event hub: following the event log with a change stream")
                    while stream.alive:
                        change = await stream.try_next()
                        if change is not None:
                            token = stream.resume_token
                            self.publish(_public(change["fullDocument"]))
        except OperationFailure as e:
            # 40573: change streams need a replica set (local single-node MongoDB). 40324 is "unrecognised pipeline
            # stage", from servers with no `$changeStream` at all. The message check catches other wordings.
            if e.code in (40573, 40324) or "replica set" in str(e).lower():
                log.info("event hub: change streams unavailable (%s); polling instead", e.code)
                return False
            raise
        except PyMongoError:
            # Before the first event we can't resume, so let `_run` retry from scratch with its back-off.
            if token is None:
                raise
            # After a network blip or failover, resume from the last token so no insert is missed.
            log.warning("event hub: change stream interrupted; resuming", exc_info=True)
            return await self._watch(db)

    async def _poll(self, db: AsyncDatabase[dict[str, Any]]) -> None:
        """Follow the log by re-reading recent events twice a second, for MongoDB without change streams."""
        self.watching = "poll"
        # Re-reading an overlap window returns events already published, so remember recent ids. The deque bounds
        # the memory (oldest id forgotten first) and the set makes the membership test O(1).
        seen: deque[str] = deque(maxlen=5000)
        seen_set: set[str] = set()
        # Start from now: a fresh hub has no streams yet, and each stream replays its own backlog from the log.
        cursor = now()
        while True:
            # Read from a little before the newest `at` seen: `at` comes from each writer's clock, so an event can
            # land with a timestamp slightly earlier than one already read. Sorted by `at` so the cursor only moves
            # forward; the limit bounds one tick's work, and the rest comes on the next tick.
            batch = (
                await db[EVENTS].find({"at": {"$gte": cursor - POLL_OVERLAP}}).sort("at", ASCENDING).limit(1000).to_list()
            )
            for ev in batch:
                if ev["_id"] in seen_set:
                    continue
                # A full deque drops its oldest id on append without telling us; forget that id from the set first
                # so the two stay in step.
                if len(seen) == seen.maxlen:
                    seen_set.discard(seen[0])
                seen.append(ev["_id"])
                seen_set.add(ev["_id"])
                self.publish(_public(ev))
                cursor = max(cursor, ev["at"])
            await asyncio.sleep(POLL_INTERVAL)


def _public(ev: EventDoc) -> EventDoc:
    """The fields a stream may send: project, sequence number and topics (never `_id` or the writer's timestamp)."""
    return {"project_id": ev["project_id"], "seq": int(ev["seq"]), "topics": list(ev.get("topics", []))}
