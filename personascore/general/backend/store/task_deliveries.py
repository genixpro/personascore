# pyright: strict
"""Durable, at-least-once worker delivery on the installation's transactional record store."""

from datetime import datetime, timedelta
from uuid import uuid4

from pydantic import BaseModel, Field
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.work.tasks import Task
from personascore.ontology.backend.stored import now

# Long enough for a crashed handler's three-minute job lease to expire before redelivery.
VISIBILITY = timedelta(minutes=5)


class TaskDelivery(BaseModel):
    """One worker's fenced claim on a task."""

    key: str = Field(alias="_id", description="Queue identifier.")
    owner: str = Field(description="Random claim id, replaced on redelivery.")
    name: str = Field(description="Registered task handler.")
    payload: dict[str, object] = Field(description="Task arguments.")


class DurableTaskQueue:
    """Persist before acknowledging enqueue. Only the current claimant can finish a task."""

    def __init__(self, db: Db) -> None:
        self.rows = db["task_deliveries"]

    async def ensure_indexes(self) -> None:
        """Index scheduled and retried work by its next delivery time."""
        await self.rows.create_index("available")

    async def put(self, task: Task) -> bool:
        """Persist one task and recognize a duplicate enqueue."""
        try:
            await self.rows.insert_one(
                {
                    "_id": task.dedupe_name or uuid4().hex,
                    "available": task.run_at or now(),
                    "name": task.name,
                    "payload": task.payload,
                }
            )
        except DuplicateKeyError:
            return False
        return True

    async def claim(self, moment: datetime) -> TaskDelivery | None:
        """Atomically lease one due task for this worker."""
        # A worker that vanishes leaves the row available as soon as its visibility lease expires.
        row = await self.rows.find_one_and_update(
            {"available": {"$lte": moment}},
            {"$set": {"available": moment + VISIBILITY, "owner": uuid4().hex}},
            return_document=ReturnDocument.AFTER,
        )
        return TaskDelivery.model_validate(row) if row else None

    async def renew(self, delivery: TaskDelivery) -> bool:
        """Keep a live claim available only to its holder."""
        result = await self.rows.update_one(
            {"_id": delivery.key, "owner": delivery.owner}, {"$set": {"available": now() + VISIBILITY}}
        )
        return bool(result.matched_count)

    async def finish(self, delivery: TaskDelivery) -> None:
        """Acknowledge completion while the worker still owns the claim."""
        await self.rows.delete_one({"_id": delivery.key, "owner": delivery.owner})
