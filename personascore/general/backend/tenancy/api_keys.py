# pyright: strict
"""Owners manage service keys with human sessions. Integrations authenticate separately from Firebase."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.agent_connections import KeyDelivery
from personascore.general.backend.store.api_keys import IssuedKey, KeyCreate, KeyInfo
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import target
from personascore.general.backend.tenancy.agent_access import active_agent_owner, mcp_connection, within_parent
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.references import bind_project
from personascore.general.backend.tenancy.scope import WorkspaceAccess, load_workspace
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.sids import SidKind

router = APIRouter(prefix="/api/workspaces/{workspace_id}/api-keys", tags=["API keys"])
bearer = HTTPBearer(auto_error=False, scheme_name="PersonaScoreKey")


async def owner(access: WorkspaceAccess = Depends(load_workspace)) -> WorkspaceAccess:
    """Only a workspace's owners may manage its credentials; a non-member has already had 404 from `load_workspace`."""
    if access.membership.role != "owner":
        raise HTTPException(403, "A workspace owner must manage API keys.")
    return access


@router.get("")
async def inventory(access: WorkspaceAccess = Depends(owner), store: Store = Depends(get_store)) -> list[KeyInfo]:
    """List key metadata and lifecycle history."""
    return await store.api_keys.inventory(access.scope)


async def check_key_data(store: Store, scope: WorkspaceScope, data: KeyCreate, parent: KeyInfo | None) -> None:
    """Require an existing project and refuse any attempt to delegate greater authority."""
    if parent and not within_parent(parent, data.project_id, list(data.grants)):
        raise HTTPException(403, "A new key cannot exceed this connection's permissions.")
    if data.project_id and not await store.projects.get(scope, data.project_id):
        raise HTTPException(404, "Project not found.")


async def rotation_data(store: Store, scope: WorkspaceScope, key_id: str) -> KeyCreate:
    """Use the live key's scope, permissions and lifetime for its replacement."""
    old = await store.api_keys.active(scope, key_id)
    if not old:
        raise HTTPException(404, "Active key not found.")
    return KeyCreate.model_validate(
        {
            "name": old.name,
            "project_id": old.project_id,
            "workspace_wide": old.project_id is None,
            "grants": old.grants,
            "expires_in_days": max(1, (old.expires_at - old.created_at).days),
        }
    )


@router.post("", status_code=201)
async def issue(
    body: KeyCreate, response: Response, access: WorkspaceAccess = Depends(owner), store: Store = Depends(get_store)
) -> IssuedKey:
    """Issue a credential and return the secret once to a browser."""
    if mcp_connection.get():
        raise HTTPException(403, "Use the private credential delivery route.")
    await check_key_data(store, access.scope, body, access.connection)
    response.headers["Cache-Control"] = "no-store"
    return await store.api_keys.issue(access.scope, body, access.membership.user_id, parent=access.connection)


@router.post("/{key_id}/rotate", status_code=201)
async def rotate(
    key_id: str, response: Response, access: WorkspaceAccess = Depends(owner), store: Store = Depends(get_store)
) -> IssuedKey:
    """Issue a replacement with the same reach. Revoke the old key after verifying the new one."""
    if mcp_connection.get():
        raise HTTPException(403, "Use the private credential delivery route.")
    data = await rotation_data(store, access.scope, key_id)
    await check_key_data(store, access.scope, data, access.connection)
    response.headers["Cache-Control"] = "no-store"
    return await store.api_keys.issue(
        access.scope, data, access.membership.user_id, replaces=key_id, parent=access.connection
    )


class AgentKeyCreate(KeyCreate):
    """An agent uses the project reference from its tool output."""

    project_id: str | None = Field(default=None, description="Project slug from get_connection or list_projects.")


class KeyDeliveryOut(BaseModel):
    """Receipt that requires the same connection to retrieve an API key privately."""

    delivery_id: str = Field(description="Give this receipt to the connected client's private credential redeemer.")


async def stage_delivery(
    store: Store,
    access: WorkspaceAccess,
    body: KeyCreate,
    replaces: str | None = None,
) -> KeyDeliveryOut:
    """Schedule a short-lived delivery without producing a model-visible bearer."""
    parent = access.connection
    if not parent:
        raise HTTPException(403, "This operation requires an agent connection.")
    await check_key_data(store, access.scope, body, parent)
    receipt = await store.agent_connections.stage_key(access.scope, parent, KeyDelivery(data=body, replaces=replaces))
    return KeyDeliveryOut(delivery_id=receipt)


@router.post("/deliveries", status_code=201, include_in_schema=False)
async def prepare_key(
    body: AgentKeyCreate, access: WorkspaceAccess = Depends(owner), store: Store = Depends(get_store)
) -> KeyDeliveryOut:
    """Prepare scoped key issuance for redemption by the originating client."""
    project = await target(store, access.scope, SidKind.project, body.project_id) if body.project_id else None
    if body.project_id and not project:
        raise HTTPException(404, "Project not found.")
    data = KeyCreate.model_validate({**body.model_dump(), "project_id": project})
    return await stage_delivery(store, access, data)


@router.post("/{key_id}/rotation-deliveries", status_code=201, include_in_schema=False)
async def prepare_rotation(
    key_id: str, access: WorkspaceAccess = Depends(owner), store: Store = Depends(get_store)
) -> KeyDeliveryOut:
    """Prepare a replacement for an active key without disclosing its secret to the model."""
    data = await rotation_data(store, access.scope, key_id)
    return await stage_delivery(store, access, data, key_id)


@router.delete("/{key_id}", status_code=204)
async def revoke(key_id: str, access: WorkspaceAccess = Depends(owner), store: Store = Depends(get_store)) -> Response:
    """End access on subsequent requests, retaining the inventory record."""
    if not await store.api_keys.revoke(access.scope, key_id, access.membership.user_id):
        raise HTTPException(404, "Active key not found.")
    return Response(status_code=204)


async def service_key(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> KeyInfo:
    """Resolve an active credential without provisioning a human account or falling back to dev sign-in."""
    token = credentials.credentials if credentials else ""
    parts = token.split(".") if len(token) < 512 else []
    key = None
    if len(parts) == 4:
        scope = WorkspaceScope(parts[1])
        if parts[0] == "psk":
            key = await store.api_keys.authenticate(scope, parts[2], token)
            if (
                key
                and key.parent_connection_id
                and not await active_agent_owner(store, key, settings.resolved_public_origin + "/api/mcp")
            ):
                key = None
        elif parts[0] == "psr":
            # Delegated access is rechecked against its connection and current approver on every call.
            grant = await store.agent_connections.delegated_grant(
                "rest", token, settings.resolved_public_origin + "/api/mcp"
            )
            if grant and await active_agent_owner(store, grant, settings.resolved_public_origin + "/api/mcp"):
                key = grant
    if key:
        await charge_api_request(store, settings, WorkspaceScope(key.workspace_id))
        return key
    raise HTTPException(401, "An active PersonaScore API key is required.", headers={"WWW-Authenticate": "Bearer"})


async def charge_api_request(store: Store, settings: Settings, scope: WorkspaceScope) -> None:
    """Rate-limit all integration surfaces against one workspace budget."""
    delay = await store.api_requests.take_request(scope, settings.public_api_requests_per_minute)
    if delay:
        raise HTTPException(429, "Workspace request limit reached.", headers={"Retry-After": str(delay)})


async def key_project(
    project_id: str, request: Request, key: KeyInfo = Depends(service_key), store: Store = Depends(get_store)
) -> Project:
    """Check project reach and ownership before any domain service can see the project."""
    scope = WorkspaceScope(key.workspace_id)
    resolved = await target(store, scope, SidKind.project, project_id)
    if resolved and (key.project_id is None or resolved == key.project_id):
        project = await store.projects.get(scope, resolved)
        if project:
            await bind_project(request, store, project.scope)
            return project
    raise HTTPException(404, "Project not found.")
