# pyright: strict
"""Who belongs to which organization: the `Membership` model and its repository, `store.memberships`.

Access to everything a tenant holds is decided here: the tenancy dependencies (tenancy/scope.py) build an
organization or project scope only for a caller with a membership.
"""

from __future__ import annotations

from pydantic import Field
from pymongo import ASCENDING

from personascore.general.backend.store.mongo import Db
from personascore.ontology.backend.enums import MemberRole
from personascore.ontology.backend.ids import OrgId
from personascore.ontology.backend.stored import StoredModel

COLLECTION = "memberships"


def membership_id(org_id: str, uid: str) -> str:
    """The id of the one membership a user can have in an organization."""
    return f"{org_id}:{uid}"


class Membership(StoredModel):
    """One user's place in one organization. `created_at` is when they joined."""

    org_id: OrgId = Field(description="The organization.")
    uid: str = Field(description="The member's user id (the Firebase uid).")
    role: MemberRole = Field(description="What the member may do there.")


class MembershipRepository:
    """Reads and writes memberships."""

    def __init__(self, db: Db) -> None:
        self._coll = db[COLLECTION]

    async def ensure_indexes(self) -> None:
        """`for_user` lists by uid; the id already makes (org, uid) unique."""
        await self._coll.create_index([("uid", ASCENDING), ("created_at", ASCENDING)])

    async def add(self, org_id: str, uid: str, role: MemberRole) -> Membership:
        """Make `uid` a member of `org_id`. A user who is already a member keeps their existing role."""
        fresh = Membership(id=membership_id(org_id, uid), org_id=org_id, uid=uid, role=role)
        # $setOnInsert only, so calling this again (the personal organization is ensured on every sign-in) never
        # demotes an owner or resets the join time.
        await self._coll.update_one({"_id": fresh.id}, {"$setOnInsert": fresh.to_mongo()}, upsert=True)
        stored = await self.get(org_id, uid)
        # The upsert above guarantees the document exists, so this only fires if it was deleted in between.
        if stored is None:
            raise LookupError(f"membership {fresh.id} vanished right after it was written")
        return stored

    async def get(self, org_id: str, uid: str) -> Membership | None:
        """The user's membership of the organization, or None if they are not a member."""
        doc = await self._coll.find_one({"_id": membership_id(org_id, uid)})
        return Membership.model_validate(doc) if doc else None

    async def for_user(self, uid: str) -> list[Membership]:
        """Every organization the user belongs to, in the order they joined."""
        docs = await self._coll.find({"uid": uid}).sort("created_at", ASCENDING).to_list()
        return [Membership.model_validate(d) for d in docs]
