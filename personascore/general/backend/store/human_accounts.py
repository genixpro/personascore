# pyright: strict
"""Operator-created accounts and revocable installation sessions."""

import hashlib
import secrets
from datetime import timedelta

from pydantic import BaseModel, Field
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from personascore.general.backend.store.database_types import Db
from personascore.ontology.backend.stored import now


class BrowserIdentity(BaseModel):
    """The minimum identity data needed for ordinary workspace membership checks."""

    user_id: str = Field(description="Persistent installation identity.")
    email: str | None = Field(default=None, description="Address supplied by the operator or identity provider.")
    email_verified: bool = Field(default=False, description="Mailbox ownership confirmed by the identity authority.")


class HumanAccounts:
    """Hash opaque session tokens before persistence. A changed password invalidates its generation."""

    def __init__(self, db: Db) -> None:
        self.accounts = db["human_accounts"]
        self.sessions = db["human_sessions"]
        self.attempts = db["human_login_attempts"]

    async def ensure_indexes(self) -> None:
        """Expire transient login records and sessions."""
        await self.attempts.create_index("expires", expireAfterSeconds=0)
        await self.sessions.create_index("expires", expireAfterSeconds=0)

    async def allow_login(self, peer: str) -> bool:
        """Bound expensive password checks per peer across server processes."""
        moment = now()
        bucket = hashlib.sha256(peer.encode()).hexdigest() + str(int(moment.timestamp()) // 60)
        row = await self.attempts.find_one_and_update(
            {"_id": bucket},
            {"$inc": {"count": 1}, "$setOnInsert": {"expires": moment + timedelta(minutes=2)}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return bool(row and row["count"] <= 20)

    async def save_password(self, email: str, password_hash: str, *, reset: bool) -> None:
        """Create an account or rotate its password and session generation."""
        fields = {"password_hash": password_hash, "generation": secrets.token_hex(16)}
        if reset:
            result = await self.accounts.update_one({"_id": email}, {"$set": fields})
            if not result.matched_count:
                raise ValueError("Account does not exist.")
            return
        try:
            await self.accounts.insert_one({"_id": email, "user_id": f"local:{secrets.token_hex(16)}", **fields})
        except DuplicateKeyError as exc:
            raise ValueError("Account already exists.") from exc

    async def password(self, email: str) -> tuple[str, str, str] | None:
        """Read the local verifier for one canonical address."""
        row = await self.accounts.find_one({"_id": email})
        return (row["user_id"], row["password_hash"], row["generation"]) if row else None

    async def issue(self, identity: BrowserIdentity, authority: str, generation: str = "") -> str:
        """Store a session digest bound to its authority and expiry."""
        token = secrets.token_urlsafe(32)
        await self.sessions.delete_many({"expires": {"$lte": now()}})
        await self.sessions.insert_one(
            {
                "_id": hashlib.sha256(token.encode()).hexdigest(),
                "identity": identity.model_dump(),
                "authority": authority,
                "generation": generation,
                "expires": now() + timedelta(hours=12),
            }
        )
        return token

    async def resolve(self, token: str, authority: str) -> BrowserIdentity | None:
        """Return the identity of a current, unrevoked session."""
        return await self.resolve_digest(hashlib.sha256(token.encode()).hexdigest(), authority)

    async def resolve_digest(self, digest: str, authority: str) -> BrowserIdentity | None:
        """Revalidate a terminal's original installation login without persisting the browser secret."""
        row = await self.sessions.find_one({"_id": digest, "authority": authority, "expires": {"$gt": now()}})
        if row is None:
            return None
        identity = BrowserIdentity.model_validate(row["identity"])
        # A concurrent reset can race a login. Compare its original generation on every request.
        if authority == "local" and not await self.accounts.find_one(
            {"_id": identity.email, "generation": row["generation"]}
        ):
            return None
        return identity

    async def revoke(self, token: str) -> None:
        """Invalidate this individual session immediately."""
        await self.sessions.delete_one({"_id": hashlib.sha256(token.encode()).hexdigest()})
