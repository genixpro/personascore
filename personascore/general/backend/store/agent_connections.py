# pyright: strict
"""Persistent OAuth clients, expiring browser requests, and workspace-owned agent connections."""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Literal

from mcp.server.auth.provider import AuthorizationParams
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import BaseModel, Field

from personascore.general.backend.store.api_keys import KeyCreate, KeyInfo
from personascore.general.backend.store.database_types import Db, Doc
from personascore.ontology.backend.ids import ProjectId, WorkspaceId
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.stored import StoredDocument, now

type Credential = Literal["code", "refresh", "access"]
type DelegatedKind = Literal["rest", "handoff", "browser"]

_CONTRACT_VERSION = 2

# How long a refresh token keeps working after it is exchanged. A client whose exchange was answered too late to
# receive (a cold start took 42 seconds) retries with the token it still holds; without this, that retry ends the
# connection. The deadline is set by the first exchange and never extended, so a retried token still dies soon.
REFRESH_GRACE = timedelta(minutes=2)

_DELEGATED: dict[DelegatedKind, tuple[str, int]] = {"rest": ("psr", 900), "handoff": ("psh", 120), "browser": ("psb", 1800)}


def digest(value: str) -> str:
    """Index high-entropy bearer secrets by digest so stored values cannot be presented."""
    return hashlib.sha256(value.encode()).hexdigest()


class PendingConsent(BaseModel):
    """A registered client's validated request awaiting an owner's explicit decision."""

    client_id: str = Field(description="Registered OAuth client.")
    name: str = Field(description="Client-supplied display name.")
    params: AuthorizationParams = Field(description="SDK-validated callback, challenge, resource, scopes and state.")


class VerifiedCredential(BaseModel):
    """Typed projection of a validated secret, including only the authorization data the SDK needs."""

    grant: KeyInfo = Field(description="Connection identity, current permissions, and workspace reach.")
    client_id: str = Field(description="Registered client bound to the credential.")
    params: AuthorizationParams = Field(description="Original authorization parameters, including audience.")
    until: datetime = Field(description="Expiration of the specific code, access token or refresh token.")


class RestCredential(BaseModel):
    """Short-lived public API access issued to a connected client's credential store."""

    access_token: str = Field(description="Bearer credential for the public REST API.", repr=False)
    token_type: Literal["Bearer"] = Field(default="Bearer", description="Authorization header scheme.")
    expires_in: int = Field(gt=0, description="Lifetime in seconds at issuance.")


class KeyDelivery(BaseModel):
    """An API key operation staged by an agent for its private client to redeem."""

    data: KeyCreate = Field(description="Validated API key settings to use on redemption.")
    replaces: str | None = Field(default=None, description="Active key that this delivery would rotate.")


class DelegatedCredential(StoredDocument):
    """An expiring credential or delivery bound to its issuing connection."""

    workspace_id: WorkspaceId = Field(description="Workspace that owns the connection.")
    project_id: ProjectId | None = Field(description="Single approved project, or null for workspace reach.")
    connection_id: str = Field(description="Parent whose revocation immediately ends this credential.")
    kind: DelegatedKind | Literal["key-delivery"] = Field(description="Audience or private operation this record serves.")
    expires_at: datetime = Field(description="Time this record stops working, independently of the TTL sweep.")
    delivery: KeyDelivery | None = Field(default=None, description="Key settings for a private delivery receipt.")


class AgentConnections:
    """Separate anonymous registration state from tenant-bound delegated credentials."""

    def __init__(self, db: Db) -> None:
        self.clients = db["agent_clients"]
        self.requests = db["agent_consent_requests"]
        self.connections = db["agent_connections"]
        self.delegated = db["agent_delegated_credentials"]

    async def ensure_indexes(self) -> None:
        """Expire abandoned consent requests and support owner inventory."""
        await self.requests.create_index("expires", expireAfterSeconds=0)
        await self.connections.create_index([("workspace_id", 1), ("id", 1)], unique=True)
        await self.delegated.create_index("expires_at", expireAfterSeconds=0)

    async def register(self, client: OAuthClientInformationFull) -> None:
        """Store the registered metadata used by the SDK's client authenticator."""
        await self.clients.insert_one({"_id": client.client_id, **client.model_dump(mode="json")})

    async def client(self, client_id: str) -> OAuthClientInformationFull | None:
        """Look up the client before trusting its callback or token exchange."""
        doc = await self.clients.find_one({"_id": client_id})
        return OAuthClientInformationFull.model_validate(doc) if doc else None

    async def pending(self, consent: PendingConsent) -> str:
        """Create an unguessable browser handoff that expires in ten minutes."""
        ticket = secrets.token_urlsafe(32)
        await self.requests.insert_one(
            {"_id": digest(ticket), "expires": now() + timedelta(minutes=10), "request": consent.model_dump(mode="json")}
        )
        return ticket

    async def request(self, ticket: str, *, consume: bool = False) -> PendingConsent | None:
        """Consume atomically on approval, checking expiry independently of Mongo's TTL sweep."""
        query = {"_id": digest(ticket), "expires": {"$gt": now()}}
        doc = await (self.requests.find_one_and_delete(query) if consume else self.requests.find_one(query))
        return PendingConsent.model_validate(doc["request"]) if doc else None

    async def approve(self, scope: WorkspaceScope, key: KeyInfo, pending: PendingConsent) -> str:
        """Attach the grant to a short-lived, single-use authorization code."""
        code = f"{scope.workspace_id}.{key.id}.{secrets.token_urlsafe(32)}"
        await self.connections.insert_one(
            {
                **key.model_dump(),
                "client_id": pending.client_id,
                "contract_version": _CONTRACT_VERSION,
                "params": pending.params.model_dump(mode="json"),
                "code": digest(code),
                "code_until": now() + timedelta(minutes=2),
            }
        )
        return code

    async def inventory(self, scope: WorkspaceScope) -> list[KeyInfo]:
        """Only return display metadata for connections owned by this workspace."""
        docs = await self.connections.find({"workspace_id": scope.workspace_id}).sort("created_at", -1).to_list()
        return [KeyInfo.model_validate(doc) for doc in docs]

    async def revoke(self, scope: WorkspaceScope, connection: str, actor: str) -> bool:
        """End the full token family in one write."""
        result = await self.connections.update_one(
            {"workspace_id": scope.workspace_id, "id": connection, "revoked_at": None},
            {"$set": {"revoked_at": now(), "revoked_by": actor}},
        )
        return bool(result.modified_count)

    @staticmethod
    def query(kind: Credential | Literal["replaced_refresh"], token: str) -> Doc:
        """Derive tenant reach from the token envelope, proving it with the secret digest."""
        parts = token.split(".") if len(token) < 512 else []
        if len(parts) != 3:
            return {"_id": None}
        return {
            "workspace_id": parts[0],
            "id": parts[1],
            kind: digest(token),
            "contract_version": _CONTRACT_VERSION,
            "revoked_at": None,
            f"{kind}_until": {"$gt": now()},
            "expires_at": {"$gt": now()},
        }

    async def credential(self, kind: Credential, token: str) -> VerifiedCredential | None:
        """Validate one credential and record use of an access token."""
        query = self.query(kind, token)
        field = kind
        if kind == "access":
            doc = await self.connections.find_one_and_update(query, {"$max": {"last_used_at": now()}})
        else:
            doc = await self.connections.find_one(query)
        # A refresh token exchanged moments ago still counts during its grace, with that grace as its expiry.
        if not doc and kind == "refresh":
            field = "replaced_refresh"
            doc = await self.connections.find_one(self.query(field, token))
        if not doc:
            return None
        return VerifiedCredential(
            grant=KeyInfo.model_validate(doc),
            client_id=doc["client_id"],
            params=AuthorizationParams.model_validate(doc["params"]),
            until=doc[f"{field}_until"],
        )

    async def issue_delegated(self, scope: WorkspaceScope, parent: KeyInfo, kind: DelegatedKind) -> tuple[str, int]:
        """Issue an audience-specific credential with a lifetime bounded by its connection."""
        if parent.workspace_id != scope.workspace_id:
            raise ValueError("The credential must use the parent connection's workspace.")
        prefix, duration = _DELEGATED[kind]
        issued = now()
        expires = min(issued + timedelta(seconds=duration), parent.expires_at)
        token = f"{prefix}.{scope.workspace_id}.{parent.id}.{secrets.token_urlsafe(32)}"
        doc = DelegatedCredential(
            id=digest(token),
            workspace_id=scope.workspace_id,
            project_id=parent.project_id,
            connection_id=parent.id,
            kind=kind,
            expires_at=expires,
        )
        await self.delegated.insert_one(doc.to_record())
        return token, max(1, int((expires - issued).total_seconds()))

    async def delegated_grant(self, kind: DelegatedKind, token: str, resource: str) -> KeyInfo | None:
        """Verify the credential and its parent. Redeem browser handoffs atomically."""
        parts = token.split(".") if len(token) < 512 else []
        if len(parts) != 4 or parts[0] != _DELEGATED[kind][0]:
            return None
        query = {
            "_id": digest(token),
            "workspace_id": parts[1],
            "connection_id": parts[2],
            "kind": kind,
            "expires_at": {"$gt": now()},
        }
        read = self.delegated.find_one_and_delete if kind == "handoff" else self.delegated.find_one
        if not await read(query):
            return None
        return await self.active_grant(WorkspaceScope(parts[1]), parts[2], resource)

    async def active_grant(self, scope: WorkspaceScope, connection_id: str, resource: str) -> KeyInfo | None:
        """Read an active parent in the same workspace and MCP resource."""
        doc = await self.connections.find_one_and_update(
            {
                "workspace_id": scope.workspace_id,
                "id": connection_id,
                "params.resource": resource,
                "contract_version": _CONTRACT_VERSION,
                "revoked_at": None,
                "expires_at": {"$gt": now()},
            },
            {"$max": {"last_used_at": now()}},
        )
        return KeyInfo.model_validate(doc) if doc else None

    async def stage_key(self, scope: WorkspaceScope, actor: KeyInfo, delivery: KeyDelivery) -> str:
        """Save only the settings for a key. No API key exists until the client redeems it."""
        handle = secrets.token_urlsafe(24)
        doc = DelegatedCredential(
            id=handle,
            workspace_id=scope.workspace_id,
            project_id=delivery.data.project_id,
            connection_id=actor.id,
            kind="key-delivery",
            expires_at=min(now() + timedelta(minutes=2), actor.expires_at),
            delivery=delivery,
        )
        await self.delegated.insert_one(doc.to_record())
        return handle

    async def consume_key(self, scope: WorkspaceScope, actor: KeyInfo, handle: str) -> KeyDelivery | None:
        """A delivery is single-use and only the same authenticated connection can redeem it."""
        doc = await self.delegated.find_one_and_delete(
            {
                "_id": handle,
                "workspace_id": scope.workspace_id,
                "connection_id": actor.id,
                "kind": "key-delivery",
                "expires_at": {"$gt": now()},
            }
        )
        return DelegatedCredential.model_validate(doc).delivery if doc else None

    async def end_browser(self, token: str) -> None:
        """End one browser session without altering the connection or concurrent sessions."""
        parts = token.split(".") if len(token) < 512 else []
        if len(parts) == 4 and parts[0] == _DELEGATED["browser"][0]:
            await self.delegated.delete_one(
                {"workspace_id": parts[1], "connection_id": parts[2], "kind": "browser", "_id": digest(token)}
            )

    async def exchange(self, kind: Literal["code", "refresh"], token: str, client_id: str) -> OAuthToken | None:
        """Consume an exact credential and issue its replacement pair in one conditional write."""
        prefix = token.rpartition(".")[0]
        access = f"{prefix}.{secrets.token_urlsafe(32)}"
        refresh = f"{prefix}.{secrets.token_urlsafe(32)}"
        query = {**self.query(kind, token), "client_id": client_id}
        update = {
            "access": digest(access),
            "refresh": digest(refresh),
            "access_until": now() + timedelta(minutes=15),
            "refresh_until": now() + timedelta(days=30),
            "code": None,
        }
        issued = OAuthToken(access_token=access, refresh_token=refresh, expires_in=900, scope="connect")
        # The exchanged refresh token starts its grace; a code is single use and gets none.
        replaced = (
            {"replaced_refresh": digest(token), "replaced_refresh_until": now() + REFRESH_GRACE} if kind == "refresh" else {}
        )
        if (await self.connections.update_one(query, {"$set": {**update, **replaced}})).modified_count:
            return issued
        # A retry with the token exchanged last: a new pair replaces the one the client never received, and the
        # grace keeps its first deadline.
        if kind == "refresh":
            retry = {**self.query("replaced_refresh", token), "client_id": client_id}
            if (await self.connections.update_one(retry, {"$set": update})).modified_count:
                return issued
        return None
