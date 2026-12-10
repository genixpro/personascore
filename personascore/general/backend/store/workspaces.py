# pyright: strict
"""Workspaces: the `Workspace` model and its repository, `store.workspaces`, for the `workspaces` collection.

A workspace is the tenant: it owns projects, and people reach them by being members of it
(store/memberships.py). Everyone gets a personal workspace the first time they sign in, so a new account can
create a project without setting anything up.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field
from pymongo import ASCENDING, ReturnDocument

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.sids import SidRepository, register
from personascore.ontology.backend.ids import id_pattern, new_id
from personascore.ontology.backend.stored import StoredId, StoredModel

COLLECTION = "workspaces"


class Workspace(StoredModel):
    """One workspace. `created_at` is when it was made."""

    # StoredId, narrowed: retyping the field as WorkspaceId would drop the `_id` alias and store the id under `id`.
    id: Annotated[StoredId, id_pattern("workspace")] = Field(description="The workspace's id, stored as MongoDB's `_id`.")
    name: str = Field(min_length=1, description="The name shown in the app.")
    personal_for: str | None = Field(
        default=None,
        description="The user_id of the user this is the personal workspace of; None for one a team made.",
    )
    created_by: str = Field(description="The user_id of the user who made it.")
    personal_starter_credits: int | None = Field(
        default=None, description="The starter credit offer when this personal workspace was created."
    )


class WorkspaceRepository:
    """Reads and writes workspaces."""

    def __init__(self, db: Db) -> None:
        self._coll = db[COLLECTION]
        self._sids = SidRepository(db)

    async def ensure_indexes(self) -> None:
        """One personal workspace per user, enforced by the database."""
        # Partial, so the many workspaces with no `personal_for` do not all collide on the missing value.
        await self._coll.create_index(
            [("personal_for", ASCENDING)], unique=True, partialFilterExpression={"personal_for": {"$type": "string"}}
        )

    async def insert(self, workspace: Workspace) -> Workspace:
        """Store a new workspace."""
        row = workspace.to_record()
        await self._coll.insert_one(row)
        await register(self._sids, COLLECTION, row)
        return workspace

    async def get(self, workspace_id: str) -> Workspace | None:
        """The workspace with this id, or None."""
        doc = await self._coll.find_one({"_id": workspace_id})
        return Workspace.model_validate(doc) if doc else None

    async def get_many(self, workspace_ids: list[str]) -> list[Workspace]:
        """The workspaces with these ids, oldest first. Ids that match nothing are left out."""
        docs = await self._coll.find({"_id": {"$in": workspace_ids}}).sort("created_at", ASCENDING).to_list()
        return [Workspace.model_validate(d) for d in docs]

    async def maintenance_ids(self) -> list[str]:
        """Enumerate tenant ids for an operator-run maintenance task."""
        return [str(row["_id"]) async for row in self._coll.find({}, {"_id": 1}).sort("_id", ASCENDING)]

    async def ensure_personal(self, user_id: str, name: str, *, starter_scores: int | None = None) -> Workspace:
        """The user's personal workspace, created on first use.

        One atomic upsert keyed by `personal_for`, so two first requests racing each other get the same
        workspace rather than two: the loser of the race matches the winner's document, and if both miss, the
        unique index refuses the second insert and its retry matches.
        """
        fresh = Workspace(
            id=new_id("workspace"),
            name=name,
            personal_for=user_id,
            created_by=user_id,
            personal_starter_credits=starter_scores,
        )
        doc = await self._coll.find_one_and_update(
            {"personal_for": user_id},
            # Everything on insert only: a later call must not rename the workspace or move its creation time.
            {"$setOnInsert": {k: v for k, v in fresh.to_record().items() if k != "personal_for"}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            raise RuntimeError("Upsert did not return the persisted document.")
        await register(self._sids, COLLECTION, doc)
        return Workspace.model_validate(doc)


def personal_name(email: str | None, name: str | None) -> str:
    """What to call a new user's personal workspace: their name, else their mailbox, else a plain default."""
    if name and name.strip():
        return f"{name.strip()}'s workspace"
    if email and "@" in email:
        return f"{email.split('@', 1)[0]}'s workspace"
    return "My workspace"
