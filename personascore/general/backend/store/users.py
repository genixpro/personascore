# pyright: strict
"""Who has signed in: the `UserRecord` model and its repository, `store.users`, for the `users` collection.

The API upserts it on every authenticated request (see `current_user` in api/auth.py), so it records who uses the
app and when they were last seen. Access control does not read it: it comes from the verified token on each
request. The model lives in the store, a lower layer than the API, so the store can read and write it.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from personascore.general.backend.store.database_types import Db
from personascore.ontology.backend.stored import StoredModel, now

# Exported so api/auth.py and store/validate.py name the collection from one place.
COLLECTION = "users"


class UserRecord(StoredModel):
    """A signed-in user. `id` is the installation user ID; `created_at` is the first time they were seen."""

    email: str | None = Field(default=None, description="The email address on the user's Firebase token.")
    name: str | None = Field(default=None, description="The display name on the user's Firebase token, if any.")
    last_seen: datetime = Field(default_factory=now, description="The last authenticated request (UTC).")


class UserRepository:
    """Records who has signed in."""

    def __init__(self, db: Db) -> None:
        self._coll = db[COLLECTION]

    async def record_seen(self, user: UserRecord) -> None:
        """Upsert a sighting: refresh what the token says and the last-seen time, keep the first-seen time."""
        await self._coll.update_one(
            {"_id": user.id},
            {
                "$set": user.model_dump(include={"email", "name", "last_seen"}),
                "$setOnInsert": {"created_at": user.created_at},
            },
            upsert=True,
        )

    async def get(self, user_id: str) -> UserRecord | None:
        """The user with this installation user ID, or None if they have never signed in."""
        doc = await self._coll.find_one({"_id": user_id})
        return UserRecord.model_validate(doc) if doc else None

    async def get_many(self, uids: list[str]) -> dict[str, UserRecord]:
        """Resolve a scoped roster's identities with one database round trip."""
        return {row["_id"]: UserRecord.model_validate(row) async for row in self._coll.find({"_id": {"$in": uids}})}
