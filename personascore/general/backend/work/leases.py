# pyright: strict
"""Leases: at most one worker on a thing at a time, without trusting any worker to finish.

A lease is a document in `work_leases` keyed by what is being worked on ("project:project_123").
Holding it means `until` is in the future and `owner` is you. A heartbeat task pushes `until`
forward while the work runs; if the worker dies the lease simply runs out and the next worker
takes it. `epoch` goes up on every acquisition, so a worker that was paused past its expiry
finds its renewals refused and `lost` set, and must stop without recording results.

The same document keeps a failure count and a "not before" time, so repeated failures on one
thing back off instead of retrying in a tight loop.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import Field
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from personascore.ontology.backend import now
from personascore.ontology.backend.stored import StoredDocument

log = logging.getLogger(__name__)

LEASES = "work_leases"
# How long a lease lasts without a renewal: the longest a dead worker can block its project. The heartbeat renews at
# a third of it, so a worker can miss a renewal (a slow database call) without losing the lease.
TTL = timedelta(minutes=3)
# "Free" is a time in the past rather than a deleted document, so the failure count and back-off on the same
# document survive a release.
FREE = datetime(1970, 1, 1, tzinfo=UTC)
# Back-off after failures doubles from one minute and stops at an hour: 1, 2, 4, ... 60 minutes.
BACKOFF_BASE = timedelta(minutes=1)
BACKOFF_MAX = timedelta(hours=1)


def project_lease_key(project_id: str) -> str:
    """Shared fence for recomputation, workpaper clearance, issuance and deletion."""
    return f"project:{project_id}"


async def ensure_indexes(db: AsyncDatabase[dict[str, Any]]) -> None:
    """Create the leases index (called from `Store.ensure_indexes`)."""
    await db[LEASES].create_index("until")


class LeaseState(StoredDocument):
    """The stored state of one lease: who holds it, until when, and how its work has been going.

    `_id` is the lease key, e.g. `project:<project id>` or `parse:<document id>`. A free lease has `until` in the past.
    """

    owner: str | None = Field(default=None, description="The holder's random id; changes on every acquire.")
    until: datetime = Field(default=FREE, description="When the hold runs out unless renewed (UTC); past means free.")
    acquired_at: datetime | None = Field(default=None, description="When the current or last holder took it.")
    epoch: int = Field(default=0, ge=0, description="How many times it has been acquired; fences out stale holders.")
    failures: int = Field(default=0, ge=0, description="Failed passes in a row on what it guards, for back-off.")
    not_before: datetime | None = Field(default=None, description="No new attempt before this time (back-off).")


class Lease:
    """A lease this process holds. Every write is conditioned on (owner, epoch), so it only ever touches our own."""

    def __init__(self, db: AsyncDatabase[dict[str, Any]], key: str, owner: str, epoch: int, ttl: timedelta) -> None:
        self.db, self.key, self.owner, self.epoch, self.ttl = db, key, owner, epoch, ttl
        self.lost = False  # True once a renewal has been refused: someone else may hold the lease now
        self._heartbeat: asyncio.Task[None] | None = None

    async def renew(self) -> bool:
        """Push `until` forward by the TTL. False (and `lost` set) if someone else has taken the lease since."""
        # The epoch in the filter is what catches a worker that was paused past its expiry: a new holder bumped
        # the epoch, so this update matches nothing even if the owner string were somehow reused.
        result = await self.db[LEASES].update_one(
            {"_id": self.key, "owner": self.owner, "epoch": self.epoch}, {"$set": {"until": now() + self.ttl}}
        )
        if result.matched_count != 1:
            self.lost = True
        return not self.lost

    async def release(self) -> None:
        """Stop the heartbeat and free the lease, unless it has already passed to someone else."""
        # Stop the heartbeat first, so a renewal racing the release can't push `until` back into the future.
        if self._heartbeat is not None:
            self._heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._heartbeat
            self._heartbeat = None
        await self.db[LEASES].update_one(
            {"_id": self.key, "owner": self.owner, "epoch": self.epoch}, {"$set": {"until": FREE}}
        )

    def start_heartbeat(self) -> None:
        """Renew the lease in the background every third of its TTL until released or lost."""
        # The 50 ms floor keeps a tiny test TTL from turning the heartbeat into a busy loop.
        interval = max(self.ttl.total_seconds() / 3, 0.05)

        async def beat() -> None:
            while True:
                await asyncio.sleep(interval)
                try:
                    if not await self.renew():
                        log.warning("lease %s was lost", self.key)
                        return
                # A failed renewal (database blip) is not a lost lease: keep beating, since `until` still has up to
                # two thirds of the TTL left. Only a refused renewal ends the heartbeat.
                except Exception:
                    log.warning("could not renew lease %s", self.key, exc_info=True)

        self._heartbeat = asyncio.create_task(beat(), name=f"lease-{self.key}")

    # -- backing off after failures -- #

    async def failed(self) -> timedelta:
        """Record a failure. Returns how long to wait before the next attempt."""
        # Not conditioned on owner/epoch: the failure count belongs to the thing, not to this holder. `or {}`
        # covers a document that no longer exists, which then counts as the first failure.
        doc = (
            await self.db[LEASES].find_one_and_update(
                {"_id": self.key}, {"$inc": {"failures": 1}}, return_document=ReturnDocument.AFTER
            )
            or {}
        )
        wait = min(BACKOFF_BASE * (2 ** max(int(doc.get("failures", 1)) - 1, 0)), BACKOFF_MAX)
        await self.db[LEASES].update_one({"_id": self.key}, {"$set": {"not_before": now() + wait}})
        return wait

    async def succeeded(self) -> None:
        """Reset the failure count and back-off after a successful attempt."""
        await self.db[LEASES].update_one({"_id": self.key}, {"$set": {"failures": 0, "not_before": None}})


async def acquire(
    db: AsyncDatabase[dict[str, Any]], key: str, *, ttl: timedelta = TTL, owner: str | None = None
) -> Lease | None:
    """Take the lease if nobody holds it. Returns None when it is held."""
    owner = owner or uuid.uuid4().hex
    t = now()
    # One atomic call does both cases. If the document exists and has run out, the filter matches and we take it.
    # If it does not exist, the upsert creates it (epoch 1). If it exists and is still held, the filter misses, the
    # upsert tries to insert a second document with the same _id, and MongoDB refuses with a duplicate key error.
    try:
        doc = await db[LEASES].find_one_and_update(
            {"_id": key, "until": {"$lt": t}},
            {"$set": {"owner": owner, "until": t + ttl, "acquired_at": t}, "$inc": {"epoch": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError:  # the document exists and its lease has not run out
        return None
    if doc is None:  # an upsert returning the document afterwards always returns one
        raise LookupError(f"lease {key} was not written")
    return Lease(db, key, owner, int(doc["epoch"]), ttl)


@asynccontextmanager
async def lease(
    db: AsyncDatabase[dict[str, Any]], key: str, *, ttl: timedelta = TTL, heartbeat: bool = True
) -> AsyncGenerator[Lease | None]:
    """Hold the lease for the length of the block. Yields None if someone else has it.

    Yielding None rather than raising lets a duplicate task simply return; the block should check `held.lost`
    before recording results, because the lease can be lost part-way through.
    """
    held = await acquire(db, key, ttl=ttl)
    if held is None:
        yield None
        return
    if heartbeat:
        held.start_heartbeat()
    # Release in `finally`, so an exception or cancellation frees the project now rather than after the TTL.
    try:
        yield held
    finally:
        await held.release()


async def lease_state(db: AsyncDatabase[dict[str, Any]], key: str) -> dict[str, Any]:
    """The lease document, or {} if the thing has never been worked on."""
    return await db[LEASES].find_one({"_id": key}) or {}


async def live(db: AsyncDatabase[dict[str, Any]], key: str) -> bool:
    """Is someone holding this lease right now?"""
    until = (await lease_state(db, key)).get("until")
    return until is not None and until > now()


async def forget(db: AsyncDatabase[dict[str, Any]], prefix: str) -> None:
    """Delete every lease whose key starts with `prefix`, failure counts included."""
    # re.escape: keys contain ":" and ids may contain other regex metacharacters; the prefix must match literally.
    # The anchored regex lets MongoDB use the _id index for the prefix scan.
    await db[LEASES].delete_many({"_id": {"$regex": f"^{re.escape(prefix)}"}})


class Leases:
    """Repository for work leases. Reached as `store.leases`, so callers never need the database handle.

    async with store.leases.hold(f"project:{project_id}") as held:
        if held is None:
            return  # someone else is already doing it
    """

    def __init__(self, db: AsyncDatabase[dict[str, Any]]) -> None:
        self._db = db

    async def ensure_indexes(self) -> None:
        """Create the index that finds expired leases."""
        await ensure_indexes(self._db)

    def hold(
        self, key: str, *, ttl: timedelta = TTL, heartbeat: bool = True
    ) -> contextlib.AbstractAsyncContextManager[Lease | None]:
        """Hold the lease on `key` for the length of the block; the block gets None if someone else has it."""
        return lease(self._db, key, ttl=ttl, heartbeat=heartbeat)

    async def state(self, key: str) -> LeaseState | None:
        """The lease on `key`, or None if the thing has never been worked on."""
        doc = await lease_state(self._db, key)
        return LeaseState.model_validate(doc) if doc else None

    async def live(self, key: str) -> bool:
        """Whether someone holds the lease on `key` right now."""
        return await live(self._db, key)

    async def forget(self, prefix: str) -> None:
        """Delete every lease whose key starts with `prefix`."""
        await forget(self._db, prefix)
