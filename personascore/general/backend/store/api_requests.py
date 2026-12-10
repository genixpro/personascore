# pyright: strict
"""Durable workspace retry receipts. One unique insert owns the right to start an operation."""

from datetime import datetime, timedelta

from pydantic import BaseModel, Field
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from personascore.general.backend.store.database_types import Db
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.stored import now


class Receipt(BaseModel):
    """Recorded intent and result for a single client request across credential rotations."""

    fingerprint: str = Field(description="Hash of operation, target, query and validated input.")
    result: str | None = Field(default=None, description="Validated JSON result once available.")
    error_status: int | None = Field(default=None, description="Known rejection by the domain service.")
    expires_at: datetime = Field(default_factory=lambda: now() + timedelta(days=1), description="End of retry protection.")


class ApiRequests:
    """A pending receipt survives worker loss to prevent repeating an uncertain charge."""

    def __init__(self, db: Db) -> None:
        self.limits = db["api_request_counts"]
        self.receipts = db["api_request_receipts"]

    async def ensure_indexes(self) -> None:
        """Expire receipts after the advertised replay window."""
        await self.limits.create_index("expires_at", expireAfterSeconds=0)
        await self.receipts.create_index("expires_at", expireAfterSeconds=0)

    async def claim(self, scope: WorkspaceScope, request_id: str, fingerprint: str) -> Receipt | None:
        """None grants ownership. A competing caller reads the existing receipt."""
        selector = {"_id": f"{scope.workspace_id}.{request_id}", **scope.filter()}
        fresh = Receipt(fingerprint=fingerprint)
        while True:
            try:
                await self.receipts.insert_one({**selector, **fresh.model_dump()})
                return None
            except DuplicateKeyError:
                doc = await self.receipts.find_one(selector)
                if doc:
                    return Receipt.model_validate(doc)
                # TTL cleanup raced the lookup. Compete again for the newly free slot.

    async def finish(
        self, scope: WorkspaceScope, request_id: str, fingerprint: str, result: str, status: int | None = None
    ) -> None:
        """Publish only into the receipt this request claimed."""
        await self.receipts.update_one(
            {"_id": f"{scope.workspace_id}.{request_id}", **scope.filter(), "fingerprint": fingerprint},
            {"$set": {"result": result, "error_status": status}},
        )

    async def take_request(self, scope: WorkspaceScope, limit: int) -> int:
        """Count requests across keys and instances. Return seconds until the next minute when over budget."""
        moment = now()
        minute = int(moment.timestamp()) // 60
        selector = {"_id": f"{scope.workspace_id}.{minute}", **scope.filter()}
        counter = await self.limits.find_one_and_update(
            selector,
            {"$inc": {"count": 1}, "$setOnInsert": {"expires_at": moment + timedelta(minutes=2)}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return 60 - moment.second if counter and counter["count"] > limit else 0
