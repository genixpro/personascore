# pyright: strict
"""Repository for the model call log, reached as `store.llm_calls`.

The `LlmCall` model belongs to the model runtime (personascore.general.backend.llm.calls), a module of the same layer as the
store, so it stays there.
"""

from __future__ import annotations

from pymongo import ASCENDING

from personascore.general.backend.llm.calls import COLLECTION, LlmCall
from personascore.general.backend.store.mongo import Db
from personascore.ontology.backend.scope import ProjectScope


class LlmCallLog:
    """Appends to the model call log, and reads a job's calls back for people investigating usage."""

    def __init__(self, db: Db) -> None:
        self._coll = db[COLLECTION]

    async def record(self, call: LlmCall) -> None:
        """Log one model call."""
        await self._coll.update_one({"_id": call.id}, {"$setOnInsert": call.to_mongo()}, upsert=True)

    async def ensure_indexes(self) -> None:
        """`for_job` reads one job's calls in order; spend per organization is summed over a period."""
        await self._coll.create_index([("job_id", ASCENDING), ("created_at", ASCENDING)])
        await self._coll.create_index([("org_id", ASCENDING), ("created_at", ASCENDING)])

    async def for_job(self, job_id: str) -> list[LlmCall]:
        """Every call made during a job, oldest first."""
        docs = await self._coll.find({"job_id": job_id}).sort("created_at", 1).to_list()
        return [LlmCall.model_validate(d) for d in docs]

    async def cost_for_job(self, scope: ProjectScope, job_id: str) -> float:
        """Total across all worker deliveries, using the deduplicated rows in the job's project."""
        cursor = self._coll.find({**scope.filter(), "job_id": job_id}, {"cost_usd": 1})
        return sum(doc.get("cost_usd") or 0.0 for doc in await cursor.to_list())
