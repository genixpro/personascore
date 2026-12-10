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
from collections import defaultdict
from collections.abc import Callable
from datetime import timedelta

from personascore.general.backend.events.log import EventDoc, EventLog
from personascore.ontology.backend import now

log = logging.getLogger(__name__)

QUEUE_SIZE = 256  # events waiting for one slow stream before it is told to reset
POLL_INTERVAL = 0.5  # seconds, when change streams are unavailable
POLL_OVERLAP = timedelta(seconds=5)  # re-read this far back to tolerate clock skew between writers
RESET: EventDoc = {"reset": True}  # put on a queue that overflowed: the browser refetches the whole project


class EventHub:
    """Fans the event log out to this instance's open streams: one watcher per process, many subscribers."""

    def __init__(self, feed: Callable[[], EventLog], mode: str = "auto") -> None:
        self._feed = feed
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
                feed = self._feed()
                if self._mode == "auto":
                    self.watching = "change_stream"
                    async for event in feed.changes():
                        self.publish(_public(event))
                await self._poll(feed)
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

    async def _poll(self, feed: EventLog) -> None:
        """Follow the durable log, tolerating skew between writers and paginating through bursts."""
        self.watching = "poll"
        seen: set[str] = set()
        start = now() - POLL_OVERLAP
        while True:
            next_start = now() - POLL_OVERLAP
            # Remember only the notices that the next overlap can return.
            overlap: set[str] = set()
            async for event in feed.recent(start):
                if event["_id"] not in seen:
                    self.publish(_public(event))
                if event["at"] >= next_start:
                    overlap.add(event["_id"])
            seen, start = overlap, next_start
            await asyncio.sleep(POLL_INTERVAL)


def _public(ev: EventDoc) -> EventDoc:
    """The fields a stream may send: project, sequence number and topics (never `_id` or the writer's timestamp)."""
    return {"project_id": ev["project_id"], "seq": int(ev["seq"]), "topics": list(ev.get("topics", []))}
