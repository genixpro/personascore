# pyright: strict
"""Organizations: the `Org` model and its repository, `store.orgs`, for the `orgs` collection.

An organization is the tenant: it owns projects, and people reach them by being members of it
(store/memberships.py). Everyone gets a personal organization the first time they sign in, so a new account can
create a project without setting anything up.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field
from pymongo import ASCENDING, ReturnDocument

from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.sids import SidRepository, register
from personascore.ontology.backend.ids import id_pattern, new_id
from personascore.ontology.backend.stored import StoredId, StoredModel

COLLECTION = "orgs"


class Org(StoredModel):
    """One organization. `created_at` is when it was made."""

    # StoredId, narrowed: retyping the field as OrgId would drop the `_id` alias and store the id under `id`.
    id: Annotated[StoredId, id_pattern("org")] = Field(description="The organization's id, stored as MongoDB's `_id`.")
    name: str = Field(min_length=1, description="The name shown in the app.")
    personal_for: str | None = Field(
        default=None,
        description="The uid of the user this is the personal organization of; None for one a team made.",
    )
    created_by: str = Field(description="The uid of the user who made it.")
    personal_starter_scores: int | None = Field(
        default=None, description="The starter score offer when this personal workspace was created."
    )


class OrgRepository:
    """Reads and writes organizations."""

    def __init__(self, db: Db) -> None:
        self._coll = db[COLLECTION]
        self._sids = SidRepository(db)

    async def ensure_indexes(self) -> None:
        """One personal organization per user, enforced by the database."""
        # Partial, so the many organizations with no `personal_for` do not all collide on the missing value.
        await self._coll.create_index(
            [("personal_for", ASCENDING)], unique=True, partialFilterExpression={"personal_for": {"$type": "string"}}
        )

    async def insert(self, org: Org) -> Org:
        """Store a new organization."""
        row = org.to_mongo()
        await self._coll.insert_one(row)
        await register(self._sids, COLLECTION, row)
        return org

    async def get(self, org_id: str) -> Org | None:
        """The organization with this id, or None."""
        doc = await self._coll.find_one({"_id": org_id})
        return Org.model_validate(doc) if doc else None

    async def get_many(self, org_ids: list[str]) -> list[Org]:
        """The organizations with these ids, oldest first. Ids that match nothing are left out."""
        docs = await self._coll.find({"_id": {"$in": org_ids}}).sort("created_at", ASCENDING).to_list()
        return [Org.model_validate(d) for d in docs]

    async def maintenance_ids(self) -> list[str]:
        """Enumerate tenant ids for an operator-run maintenance task."""
        return [str(row["_id"]) async for row in self._coll.find({}, {"_id": 1}).sort("_id", ASCENDING)]

    async def ensure_personal(self, uid: str, name: str, *, starter_scores: int | None = None) -> Org:
        """The user's personal organization, created on first use.

        One atomic upsert keyed by `personal_for`, so two first requests racing each other get the same
        organization rather than two: the loser of the race matches the winner's document, and if both miss, the
        unique index refuses the second insert and its retry matches.
        """
        fresh = Org(id=new_id("org"), name=name, personal_for=uid, created_by=uid, personal_starter_scores=starter_scores)
        doc = await self._coll.find_one_and_update(
            {"personal_for": uid},
            # Everything on insert only: a later call must not rename the organization or move its creation time.
            {"$setOnInsert": {k: v for k, v in fresh.to_mongo().items() if k != "personal_for"}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            raise RuntimeError("Upsert did not return the persisted document.")
        await register(self._sids, COLLECTION, doc)
        return Org.model_validate(doc)


def personal_name(email: str | None, name: str | None) -> str:
    """What to call a new user's personal organization: their name, else their mailbox, else a plain default."""
    if name and name.strip():
        return f"{name.strip()}'s workspace"
    if email and "@" in email:
        return f"{email.split('@', 1)[0]}'s workspace"
    return "My workspace"
