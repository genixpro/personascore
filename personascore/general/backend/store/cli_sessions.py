# pyright: strict
"""Account-bound approvals and revocable sessions for the first-party terminal."""

import base64
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from personascore.general.backend.store.database_types import Db, Doc
from personascore.ontology.backend.stored import now


class SessionInfo(BaseModel):
    """Public metadata for a terminal authorized by the account holder."""

    id: str = Field(description="Identifier for revoking this terminal.")
    created_at: datetime = Field(description="When the browser approved access.")
    expires_at: datetime = Field(description="Absolute session expiry.")


class TerminalIdentity(SessionInfo):
    """Original human identity and sign-in time used for account revocation checks."""

    user_id: str = Field(description="The account that approved this terminal.")
    browser_digest: str | None = Field(default=None, description="Approving installation session digest.")
    auth_time: float = Field(description="Original verified sign-in timestamp.")


class TokenPair(BaseModel):
    """Secrets disclosed only on successful code or refresh exchange."""

    access_token: str = Field(repr=False, description="Short-lived first-party API bearer.")
    refresh_token: str = Field(repr=False, description="Single-use refresh credential.")
    expires_in: int = Field(default=600, description="Seconds until the access token expires.")


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class CliSessions:
    """Keep only secret digests and rotate both credentials with one conditional update."""

    def __init__(self, db: Db) -> None:
        self.collection = db["cli_sessions"]

    async def ensure_indexes(self) -> None:
        """Expire abandoned approvals and completed sessions."""
        await self.collection.create_index("expires_at", expireAfterSeconds=0)
        await self.collection.create_index("user_id")

    async def approve(
        self, *, user_id: str, challenge: str, origin: str, auth_time: float, browser_digest: str | None = None
    ) -> str:
        """Bind a short-lived browser approval to the original login and terminal."""
        session = secrets.token_urlsafe(18)
        code = f"psc.{session}.{secrets.token_urlsafe(32)}"
        created = now()
        await self.collection.insert_one(
            {
                "_id": session,
                "id": session,
                "user_id": user_id,
                "origin": origin,
                "auth_time": auth_time,
                "browser_digest": browser_digest,
                "code": _digest(code),
                "challenge": challenge,
                "created_at": created,
                "expires_at": created + timedelta(minutes=2),
            }
        )
        return code

    @staticmethod
    def _query(token: str, kind: Literal["access", "refresh", "code"], origin: str) -> Doc:
        parts = token.split(".")
        if len(parts) != 3 or parts[0] != {"access": "pscli", "refresh": "pscrt", "code": "psc"}[kind]:
            return {"_id": None}
        return {"_id": parts[1], kind: _digest(token), "origin": origin, "expires_at": {"$gt": now()}}

    async def exchange(self, code: str, verifier: str, origin: str) -> TokenPair | None:
        """Consume a code only when the terminal presents the original PKCE verifier."""
        query = self._query(code, "code", origin)
        query["challenge"] = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        return await self._rotate(query, initial=True)

    async def refresh(self, token: str, origin: str) -> TokenPair | None:
        """Replace the current pair and preserve the original absolute expiry."""
        return await self._rotate(self._query(token, "refresh", origin), initial=False)

    async def _rotate(self, query: Doc, *, initial: bool) -> TokenPair | None:
        session = query["_id"]
        pair = TokenPair(
            access_token=f"pscli.{session}.{secrets.token_urlsafe(32)}",
            refresh_token=f"pscrt.{session}.{secrets.token_urlsafe(32)}",
        )
        fields: Doc = {
            "access": _digest(pair.access_token),
            "refresh": _digest(pair.refresh_token),
            "access_until": now() + timedelta(seconds=pair.expires_in),
        }
        if initial:
            fields.update(code=None, challenge=None, expires_at=now() + timedelta(days=30))
        updated = await self.collection.update_one(query, {"$set": fields})
        return pair if updated.modified_count else None

    async def identity(self, token: str, origin: str) -> TerminalIdentity | None:
        """Read the account only while both the access token and session remain active."""
        query = self._query(token, "access", origin)
        query["access_until"] = {"$gt": now()}
        doc = await self.collection.find_one(query)
        return TerminalIdentity.model_validate(doc) if doc else None

    async def inventory(self, user_id: str) -> list[SessionInfo]:
        """List approved terminals for the signed-in account."""
        docs = await self.collection.find({"user_id": user_id, "code": None, "expires_at": {"$gt": now()}}).to_list()
        return [SessionInfo.model_validate(doc) for doc in docs]

    async def revoke(self, user_id: str, session: str) -> bool:
        """Remove every credential in this account's selected session."""
        return bool((await self.collection.delete_one({"_id": session, "user_id": user_id})).deleted_count)

    async def disconnect(self, token: str, origin: str) -> None:
        """End the caller's session even if its last access token has expired."""
        await self.collection.delete_one(self._query(token, "refresh", origin))
