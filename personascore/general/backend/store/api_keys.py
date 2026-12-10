# pyright: strict
"""Workspace service credentials. Only the one-time issuance response contains a bearer secret."""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pymongo import ReturnDocument

from personascore.general.backend.store.database_types import Db
from personascore.ontology.backend.ids import ProjectId, WorkspaceId, new_id
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.stored import now

type Grant = Literal["read", "write", "run", "create_projects"]
type AgentGrant = Grant | Literal["team", "billing", "credentials"]


class CredentialCreate[T: AgentGrant](BaseModel):
    """A project credential unless workspace-wide reach is explicitly requested."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80, description="Integration name shown to workspace owners.")
    project_id: ProjectId | None = Field(default=None, description="The single project this credential can reach.")
    workspace_wide: bool = Field(default=False, description="Explicitly allow access across this workspace.")
    grants: list[T] = Field(default_factory=list, min_length=1, description="Allowed operations.")
    expires_in_days: int = Field(default=90, ge=1, le=365, description="Lifetime in days from issuance.")

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        """Require exactly one reach and reserve project creation for workspace keys."""
        if self.workspace_wide == bool(self.project_id):
            raise ValueError("Select a project or request workspace-wide access.")
        if not self.workspace_wide and {"create_projects", "team", "billing", "credentials"}.intersection(self.grants):
            raise ValueError("Workspace permissions require workspace-wide access.")
        return self


class KeyCreate(CredentialCreate[Grant]):
    """A conventional API key keeps the public REST operations and defaults to read permission."""

    grants: list[Grant] = Field(default_factory=lambda: ["read"], min_length=1, description="Allowed API operations.")


class KeyInfo(BaseModel):
    """Inventory and lifecycle audit record, safe to display after issuance."""

    id: str = Field(description="Public credential identifier.")
    workspace_id: WorkspaceId = Field(description="Owning workspace.")
    project_id: ProjectId | None = Field(description="Restricted project, or null for workspace reach.")
    name: str = Field(description="Integration name.")
    grants: list[AgentGrant] = Field(description="Operations the owner granted.")
    created_by: str = Field(description="Account that issued the key.")
    created_at: datetime = Field(default_factory=now, description="Time of issuance.")
    expires_at: datetime = Field(description="Time access ends.")
    last_used_at: datetime | None = Field(default=None, description="Last successful authentication.")
    revoked_at: datetime | None = Field(default=None, description="Time of revocation.")
    revoked_by: str | None = Field(default=None, description="Account that revoked access.")
    replaces: str | None = Field(default=None, description="Credential replaced during rotation.")
    parent_connection_id: str | None = Field(
        default=None, description="Connection that authorized this delegated credential."
    )


class IssuedKey(BaseModel):
    """One-time delivery to the issuing owner."""

    key: KeyInfo = Field(description="Inventory record.")
    secret: str = Field(repr=False, description="Bearer credential. Save in a secret manager now.")


class ApiKeys:
    """Every lookup includes the workspace, which is encoded in the bearer credential."""

    def __init__(self, db: Db) -> None:
        self.keys = db["api_keys"]

    async def ensure_indexes(self) -> None:
        """Support the owner inventory and unique workspace-scoped credential lookup."""
        await self.keys.create_index([("workspace_id", 1), ("id", 1)], unique=True)

    async def issue(
        self,
        scope: WorkspaceScope,
        data: KeyCreate,
        actor: str,
        *,
        replaces: str | None = None,
        parent: KeyInfo | None = None,
    ) -> IssuedKey:
        """Generate independent lookup and secret material, storing only the latter's digest."""
        issued_at = now()
        expires = issued_at + timedelta(days=data.expires_in_days)
        info = KeyInfo(
            id=new_id("key"),
            workspace_id=scope.workspace_id,
            project_id=data.project_id,
            name=data.name,
            grants=list(data.grants),
            created_by=actor,
            created_at=issued_at,
            expires_at=min(expires, parent.expires_at) if parent else expires,
            replaces=replaces,
            parent_connection_id=parent.id if parent else None,
        )
        secret = f"psk.{scope.workspace_id}.{info.id}.{secrets.token_urlsafe(32)}"
        await self.keys.insert_one(
            {"_id": info.id, **info.model_dump(), "digest": hashlib.sha256(secret.encode()).hexdigest()}
        )
        return IssuedKey(key=info, secret=secret)

    async def inventory(self, scope: WorkspaceScope) -> list[KeyInfo]:
        """Include revoked keys so the owner can audit their history."""
        return [
            KeyInfo.model_validate(d) async for d in self.keys.find(scope.filter(), {"digest": 0}).sort("created_at", -1)
        ]

    async def active(self, scope: WorkspaceScope, key_id: str) -> KeyInfo | None:
        """Find an active replacement source inside its owner's workspace."""
        doc = await self.keys.find_one({**scope.filter(), "id": key_id, "revoked_at": None, "expires_at": {"$gt": now()}})
        return KeyInfo.model_validate(doc) if doc else None

    async def authenticate(self, scope: WorkspaceScope, key_id: str, token: str) -> KeyInfo | None:
        """Check the secret, expiry and revocation in the same operation that records use."""
        doc = await self.keys.find_one_and_update(
            {
                **scope.filter(),
                "id": key_id,
                "digest": hashlib.sha256(token.encode()).hexdigest(),
                "revoked_at": None,
                "expires_at": {"$gt": now()},
            },
            {"$max": {"last_used_at": now()}},
            return_document=ReturnDocument.AFTER,
        )
        return KeyInfo.model_validate(doc) if doc else None

    async def revoke(self, scope: WorkspaceScope, key_id: str, actor: str) -> bool:
        """Preserve the account and time of the first revocation."""
        result = await self.keys.update_one(
            {**scope.filter(), "id": key_id, "revoked_at": None}, {"$set": {"revoked_at": now(), "revoked_by": actor}}
        )
        return bool(result.matched_count)
