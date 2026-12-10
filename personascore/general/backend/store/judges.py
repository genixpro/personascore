# pyright: strict
"""Workspace Judge definitions and deployment-wide, immutable weekly pricing snapshots."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field
from pymongo import ReturnDocument

from personascore.general.backend.billing.judge_prices import PriceBook
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.store.database_types import Db
from personascore.ontology.backend.ids import WorkspaceId, new_id
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.stored import StoredModel


class SavedJudge(StoredModel):
    """A workspace-owned template. A quote copies the revision selected by its caller."""

    workspace_id: WorkspaceId = Field(description="Workspace owning the Judge.")
    name: str = Field(min_length=1, max_length=100, description="Workspace display name.")
    config: JudgeConfiguration = Field(description="Ordered grading slots and criteria per request.")
    revision: int = Field(default=1, ge=1, description="Revision required for an edit.")
    archived: bool = Field(default=False, description="Whether the Judge was removed from selection.")


class JudgeRepository:
    """Workspace-scoped Judge edits and atomic publication of the deployment price book."""

    def __init__(self, db: Db) -> None:
        self._judges = db["workspace_judges"]
        self._books = db["judge_price_books"]

    async def create(self, scope: WorkspaceScope, name: str, config: JudgeConfiguration) -> SavedJudge:
        """Insert a new named Judge at its first revision."""
        saved = SavedJudge(id=new_id("judge"), workspace_id=scope.workspace_id, name=name, config=config)
        await self._judges.insert_one(saved.to_record())
        return saved

    async def list(self, scope: WorkspaceScope) -> list[SavedJudge]:
        """Read the available Judges in the member's workspace."""
        rows = self._judges.find({**scope.filter(), "archived": False}).sort("name", 1)
        return [SavedJudge.model_validate(row) async for row in rows]

    async def get(self, scope: WorkspaceScope, judge_id: str) -> SavedJudge | None:
        """Resolve the scoped Judge by its stable identifier."""
        row = await self._judges.find_one({**scope.filter(), "_id": judge_id})
        return SavedJudge.model_validate(row) if row else None

    async def revise(
        self, scope: WorkspaceScope, judge_id: str, revision: int, name: str, config: JudgeConfiguration, *, archived: bool
    ) -> SavedJudge | None:
        """Apply an edit if the workspace and expected revision still match."""
        revised = SavedJudge(
            id=judge_id, workspace_id=scope.workspace_id, revision=revision + 1, name=name, config=config, archived=archived
        )
        fields = revised.model_dump(exclude={"id", "workspace_id", "created_at"})
        row = await self._judges.find_one_and_update(
            {**scope.filter(), "_id": judge_id, "revision": revision}, {"$set": fields}, return_document=ReturnDocument.AFTER
        )
        return SavedJudge.model_validate(row) if row else None

    async def active_book(self) -> tuple[str, PriceBook] | None:
        """Read the most recently published deployment snapshot."""
        row = await self._books.find_one({}, sort=[("_id", -1)])
        return (str(row["_id"]), PriceBook.model_validate(row["book"])) if row else None

    async def publish(self, week: datetime, book: PriceBook) -> None:
        """Keep the first complete estimate published for this UTC week."""
        await self._books.update_one(
            {"_id": week.date().isoformat()}, {"$setOnInsert": {"book": book.model_dump(mode="json")}}, upsert=True
        )
