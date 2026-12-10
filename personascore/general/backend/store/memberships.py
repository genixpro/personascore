# pyright: strict
"""Who belongs to which workspace: the `Membership` model and its repository, `store.memberships`.

Access to everything a tenant holds is decided here: the tenancy dependencies (tenancy/scope.py) build an
workspace or project scope only for a caller with a membership.
"""

from __future__ import annotations

from pydantic import Field
from pymongo import ASCENDING

from personascore.general.backend.store.database_types import Db
from personascore.ontology.backend.enums import MemberRole
from personascore.ontology.backend.ids import WorkspaceId
from personascore.ontology.backend.stored import StoredModel

COLLECTION = "memberships"


def membership_id(workspace_id: str, user_id: str) -> str:
    """The id of the one membership a user can have in a workspace."""
    return f"{workspace_id}:{user_id}"


class Membership(StoredModel):
    """One user's place in one workspace. `created_at` is when they joined."""

    workspace_id: WorkspaceId = Field(description="The workspace.")
    user_id: str = Field(description="The member's user id.")
    role: MemberRole = Field(description="What the member may do there.")


class MembershipRepository:
    """Reads and writes memberships."""

    def __init__(self, db: Db) -> None:
        self._coll = db[COLLECTION]

    async def ensure_indexes(self) -> None:
        """`for_user` lists by user_id; the id already makes (workspace, user_id) unique."""
        await self._coll.create_index([("user_id", ASCENDING), ("created_at", ASCENDING)])

    async def add(self, workspace_id: str, user_id: str, role: MemberRole) -> Membership:
        """Make `user_id` a member of `workspace_id`. A user who is already a member keeps their existing role."""
        fresh = Membership(id=membership_id(workspace_id, user_id), workspace_id=workspace_id, user_id=user_id, role=role)
        # $setOnInsert only, so calling this again (the personal workspace is ensured on every sign-in) never
        # demotes an owner or resets the join time.
        await self._coll.update_one({"_id": fresh.id}, {"$setOnInsert": fresh.to_record()}, upsert=True)
        stored = await self.get(workspace_id, user_id)
        # The upsert above guarantees the document exists, so this only fires if it was deleted in between.
        if stored is None:
            raise LookupError(f"membership {fresh.id} vanished right after it was written")
        return stored

    async def get(self, workspace_id: str, user_id: str) -> Membership | None:
        """The user's membership of the workspace, or None if they are not a member."""
        doc = await self._coll.find_one({"_id": membership_id(workspace_id, user_id)})
        return Membership.model_validate(doc) if doc else None

    async def for_user(self, user_id: str) -> list[Membership]:
        """Every workspace the user belongs to, in the order they joined."""
        docs = await self._coll.find({"user_id": user_id}).sort("created_at", ASCENDING).to_list()
        return [Membership.model_validate(d) for d in docs]
