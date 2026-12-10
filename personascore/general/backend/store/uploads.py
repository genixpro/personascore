# pyright: strict
"""Project-owned immutable document upload reservations."""

from datetime import timedelta
from typing import Literal

from pydantic import Field

from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend import now
from personascore.ontology.backend.scope import ProjectScope

UploadState = Literal["waiting", "preparing", "ready", "failed"]


class Upload(ProjectDocument):
    """A version of a native file, pinned by byte length and SHA-256 before transfer."""

    generation: str | None = Field(default=None, description="Immutable Cloud Storage generation selected for scanning.")
    filename: str = Field(description="Original display filename.")
    size: int = Field(description="Reserved input byte count.")
    sha256: str = Field(description="Digest committed before the transfer.")
    state: UploadState = Field(default="waiting", description="Preparation status.")
    detail: str | None = Field(default=None, description="Safe user-facing failure reason.")
    pages: int = Field(default=0, ge=0, description="Prepared page count.")


class UploadRepository(ScopedRepository[Upload]):
    """Keep quota accounting and preparation state within the authenticated workspace."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, "document_uploads", Upload)

    async def ensure_indexes(self) -> None:
        """Support per-workspace quotas and bounded recovery scans."""
        await super().ensure_indexes()
        await self._coll.create_index([("org_id", 1), ("created_at", 1)])
        await self._coll.create_index([("state", 1), ("created_at", 1)])
        await self._coll.create_index("next_review_at", partialFilterExpression={"next_review_at": {"$exists": True}})

    async def preparing(self, scope: ProjectScope, uid: str, generation: str | None) -> None:
        """Bind the first completed transfer to the worker before its task becomes visible."""
        await self._coll.update_one(
            {**scope.filter(), "_id": uid, "state": "waiting"}, {"$set": {"state": "preparing", "generation": generation}}
        )

    async def recent(self, scope: ProjectScope) -> int:
        """Count all reservations, including abandoned uploads, towards the daily intake budget."""
        return await self._coll.count_documents({"org_id": scope.org_id, "created_at": {"$gte": now() - timedelta(days=1)}})

    async def transition(
        self,
        scope: ProjectScope,
        upload_id: str,
        before: UploadState,
        after: UploadState,
        *,
        pages: int = 0,
        detail: str | None = None,
    ) -> None:
        """A stale worker cannot overwrite a completed version."""
        await self._coll.update_one(
            {**scope.filter(), "_id": upload_id, "state": before},
            {"$set": {"state": after, "pages": pages, "detail": detail}},
        )

    async def maintenance_batch(self, limit: int = 32) -> list[Upload]:
        """Older releases and lost tasks are revisited in bounded batches by the service sweeper."""
        cursor = (
            self._coll.find(
                {
                    "$or": [
                        {"next_review_at": {"$lt": now()}},
                        {"state": "preparing", "created_at": {"$lt": now() - timedelta(minutes=5)}},
                        {
                            "state": {"$in": ["ready", "waiting", "failed"]},
                            "retained": {"$ne": True},
                            "created_at": {"$lt": now() - timedelta(days=1)},
                        },
                    ]
                }
            )
            .sort("created_at", 1)
            .limit(limit)
        )
        return [Upload.model_validate(row) async for row in cursor]

    async def retain(self, scope: ProjectScope, uid: str) -> None:
        """Mark an upload referenced by permanent run history."""
        await self._coll.update_one(
            {**scope.filter(), "_id": uid}, {"$set": {"retained": True, "next_review_at": now() + timedelta(days=7)}}
        )

    async def bind_file(self, scope: ProjectScope, uid: str, filename: str, size: int, digest: str) -> None:
        """Only the first chooser may bind an empty browser handoff to native bytes."""
        await self._coll.update_one(
            {**scope.filter(), "_id": uid, "state": "waiting", "sha256": ""},
            {"$set": {"filename": filename, "size": size, "sha256": digest}},
        )
