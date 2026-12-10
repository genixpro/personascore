# pyright: strict
"""Delegate protocol validation to the MCP SDK and bind each approval to a current workspace owner."""

from collections.abc import Callable
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from mcp.server.auth.handlers.token import TokenErrorResponse, TokenHandler
from mcp.server.auth.middleware.client_auth import ClientAuthenticator
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import BaseModel, Field
from starlette.requests import Request

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.agent_connections import (
    Credential,
    PendingConsent,
    RestCredential,
    VerifiedCredential,
)
from personascore.general.backend.store.api_keys import AgentGrant, CredentialCreate, IssuedKey, KeyInfo
from personascore.general.backend.store.references import reference
from personascore.general.backend.tenancy.agent_access import BROWSER_COOKIE, active_agent_owner, within_parent
from personascore.general.backend.tenancy.api_keys import bearer, charge_api_request, check_key_data, owner, rotation_data
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.scope import WorkspaceAccess
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.sids import SidKind
from personascore.ontology.backend.stored import now

router = APIRouter(prefix="/api", tags=["Agent connections"])


class ConsentInfo(BaseModel):
    """Identify the requesting client and the destination that will receive authorization."""

    name: str = Field(description="Registered client display name.")
    callback: str = Field(description="Validated redirect URI.")


class AgentInventory(BaseModel):
    """The canonical MCP endpoint and this workspace's revocable connections."""

    endpoint: str = Field(description="Paste this URL into the MCP client.")
    connections: list[KeyInfo] = Field(description="Active and past workspace authorizations.")


class AgentApproval(CredentialCreate[AgentGrant]):
    """The selected workspace reach and grants for a pending browser request."""

    grants: list[AgentGrant] = Field(default_factory=lambda: ["read"], min_length=1, description="Allowed operations.")
    ticket: str = Field(min_length=32, max_length=100, description="Single-use pending consent request.")


class OAuthProvider(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    """Implement the SDK's storage callbacks with atomic exchanges and owner-bound grants."""

    def __init__(self, origin: str, store: Callable[[], Store] = Store) -> None:
        self.origin = origin
        self.resource = origin + "/api/mcp"
        self.store = store

    async def token_request(self, request: Request) -> Response:
        """Check the exchange's resource before the SDK can redeem a code or rotate a refresh token."""
        handler = TokenHandler(self, ClientAuthenticator(self))
        targets = (await request.form()).getlist("resource")
        if targets and targets != [self.resource]:
            return handler.response(TokenErrorResponse(error="invalid_target", error_description="Unknown MCP resource."))
        return await handler.handle(request)

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        """Retrieve registered client metadata for the SDK."""
        return await self.store().agent_connections.client(client_id)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        """Allow secure remote callbacks and HTTP loopback for desktop clients."""
        for uri in client_info.redirect_uris or []:
            loopback = uri.scheme == "http" and uri.host in {"localhost", "127.0.0.1", "[::1]"}
            if (uri.scheme != "https" and not loopback) or uri.fragment or uri.username or uri.password:
                raise RegistrationError("invalid_redirect_uri", "Use an HTTPS or loopback callback.")
        await self.store().agent_connections.register(client_info)

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        """Send the browser to consent only for this MCP resource."""
        if params.resource not in (None, self.resource):
            raise AuthorizeError("invalid_target", "Unknown Persona Score resource.")
        params.resource = self.resource
        pending = PendingConsent(
            client_id=client.client_id or "", name=(client.client_name or "MCP client")[:80], params=params
        )
        ticket = await self.store().agent_connections.pending(pending)
        return f"{self.origin}/agent-consent?request={ticket}"

    async def active(self, kind: Credential, token: str) -> VerifiedCredential | None:
        """Both the grant and its human owner must remain active at the configured origin."""
        store = self.store()
        doc = await store.agent_connections.credential(kind, token)
        if doc and doc.params.resource == self.resource and await active_agent_owner(store, doc.grant, self.resource):
            return doc
        return None

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        """Return the bound PKCE challenge and redirect for verification by the SDK."""
        doc = await self.active("code", authorization_code)
        if doc and doc.client_id == client.client_id:
            params = doc.params
            return AuthorizationCode(
                code=authorization_code,
                client_id=doc.client_id,
                scopes=["connect"],
                code_challenge=params.code_challenge,
                redirect_uri=params.redirect_uri,
                resource=params.resource,
                redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
                expires_at=doc.until.timestamp(),
            )
        return None

    async def exchange(self, kind: Literal["code", "refresh"], token: str, client: OAuthClientInformationFull) -> OAuthToken:
        """Only the first redemption of the presented secret issues a new pair."""
        result = await self.store().agent_connections.exchange(kind, token, client.client_id or "")
        if not result:
            raise TokenError("invalid_grant", "This credential has expired or has already been exchanged.")
        return result

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        """Consume the verified code."""
        return await self.exchange("code", authorization_code.code, client)

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        """Reject expired, revoked and cross-client refresh tokens."""
        doc = await self.active("refresh", refresh_token)
        if doc and doc.client_id == client.client_id:
            return RefreshToken(
                token=refresh_token,
                client_id=doc.client_id,
                scopes=["connect"],
                resource=self.resource,
                expires_at=int(doc.until.timestamp()),
            )
        return None

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthToken:
        """Rotate the access and refresh tokens as one operation."""
        if scopes != ["connect"]:
            raise TokenError("invalid_scope")
        return await self.exchange("refresh", refresh_token.token, client)

    async def load_access_token(self, token: str) -> AccessToken | None:
        """Attach only the verified grant metadata to this request."""
        doc = await self.active("access", token)
        if doc:
            return AccessToken(
                token=token,
                client_id=doc.client_id,
                scopes=["connect"],
                resource=self.resource,
                subject=doc.grant.created_by,
                expires_at=int(doc.until.timestamp()),
                claims=doc.grant.model_dump(mode="json"),
            )
        return None

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        """End the underlying owner consent when the client disconnects."""
        workspace, connection, _secret = token.token.split(".")
        await self.store().agent_connections.revoke(WorkspaceScope(workspace), connection, token.client_id)


async def exchange_parent(
    credentials: HTTPAuthorizationCredentials | None,
    settings: Settings,
    store: Store,
) -> VerifiedCredential:
    """Validate the MCP OAuth bearer before minting a separate audience credential."""
    provider = OAuthProvider(settings.resolved_public_origin, lambda: store)
    parent = await provider.active("access", credentials.credentials) if credentials else None
    if parent is None:
        raise HTTPException(401, "An active MCP access token is required.", headers={"WWW-Authenticate": "Bearer"})
    await charge_api_request(store, settings, WorkspaceScope(parent.grant.workspace_id))
    return parent


@router.post("/agent-credentials/rest", status_code=201, include_in_schema=False)
async def exchange_rest(
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> RestCredential:
    """Exchange a connection bearer directly with a client, outside model-visible tool results."""
    parent = await exchange_parent(credentials, settings, store)
    response.headers["Cache-Control"] = "no-store"
    token, expires = await store.agent_connections.issue_delegated(
        WorkspaceScope(parent.grant.workspace_id), parent.grant, "rest"
    )
    return RestCredential(access_token=token, expires_in=expires)


class KeyRedemption(BaseModel):
    """Reference to a credential operation prepared by this MCP connection."""

    delivery_id: str = Field(min_length=32, max_length=64, description="Receipt returned by the MCP key tool.")


@router.post("/agent-credentials/api-key", status_code=201, include_in_schema=False)
async def redeem_key(
    body: KeyRedemption,
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> IssuedKey:
    """Issue the staged key through the OAuth client's private HTTP channel."""
    parent = await exchange_parent(credentials, settings, store)
    key = parent.grant
    if key.project_id or "credentials" not in key.grants:
        raise HTTPException(403, "Managing credentials requires the workspace credential permission.")
    scope = WorkspaceScope(key.workspace_id)
    delivery = await store.agent_connections.consume_key(scope, key, body.delivery_id)
    if not delivery:
        raise HTTPException(404, "The key delivery has expired or was already used.")
    # The replaced key may have changed state since staging. Recheck it before issuing the replacement.
    data = await rotation_data(store, scope, delivery.replaces) if delivery.replaces else delivery.data
    await check_key_data(store, scope, data, key)
    response.headers["Cache-Control"] = "no-store"
    return await store.api_keys.issue(scope, data, key.created_by, replaces=delivery.replaces, parent=key)


class BrowserHandoff(BaseModel):
    """One-time sign-in material delivered only to the connected client and isolated browser."""

    code: str = Field(
        min_length=32, max_length=512, repr=False, description="One-time code to POST to the browser redemption endpoint."
    )


class BrowserEntry(BaseModel):
    """The application path to open after a delegated browser session begins."""

    path: str = Field(description="Same-origin path to the workspace or approved project.")


@router.post("/agent-credentials/browser", status_code=201, include_in_schema=False)
async def issue_browser(
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> BrowserHandoff:
    """Create a one-time browser handoff with exactly the connection's approved permissions."""
    parent = await exchange_parent(credentials, settings, store)
    response.headers["Cache-Control"] = "no-store"
    token, _expires = await store.agent_connections.issue_delegated(
        WorkspaceScope(parent.grant.workspace_id), parent.grant, "handoff"
    )
    return BrowserHandoff(code=token)


@router.post("/agent-credentials/browser/redeem", include_in_schema=False)
async def redeem_browser(
    body: BrowserHandoff,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> BrowserEntry:
    """Consume a one-time code and set a cookie in the isolated browser."""
    if request.headers.get("Origin") != settings.resolved_public_origin or request.headers.get("Authorization"):
        raise HTTPException(403, "Redeem the handoff from the Persona Score browser origin.")
    key = await store.agent_connections.delegated_grant("handoff", body.code, settings.resolved_public_origin + "/api/mcp")
    if not key or not await active_agent_owner(store, key, settings.resolved_public_origin + "/api/mcp"):
        raise HTTPException(401, "The browser handoff has expired or was already used.")
    # Derive the entry path from signed scope, never a return URL supplied by the client.
    scope = WorkspaceScope(key.workspace_id)
    kind, owner_id = (SidKind.project, key.project_id) if key.project_id else (SidKind.workspace, key.workspace_id)
    name = await reference(store, scope, kind, owner_id, segment=True)
    token, expires = await store.agent_connections.issue_delegated(scope, key, "browser")
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        BROWSER_COOKIE,
        token,
        max_age=expires,
        secure=settings.resolved_public_origin.startswith("https://"),
        httponly=True,
        samesite="strict",
        path="/api",
    )
    return BrowserEntry(path=f"/{'p' if key.project_id else 'o'}/{name}")


@router.delete("/agent-credentials/browser", status_code=204, include_in_schema=False)
async def end_browser(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> None:
    """Revoke the current browser cookie without ending the underlying MCP connection."""
    if request.headers.get("Origin") != settings.resolved_public_origin:
        raise HTTPException(403, "End the session from the Persona Score browser origin.")
    await store.agent_connections.end_browser(request.cookies.get(BROWSER_COOKIE, ""))
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(BROWSER_COOKIE, path="/api")


@router.get("/agent-consent/{ticket}")
async def consent(ticket: str, store: Store = Depends(get_store), _user: User = Depends(current_user)) -> ConsentInfo:
    """Display the registered callback so the owner can identify who is requesting access."""
    pending = await store.agent_connections.request(ticket)
    if not pending:
        raise HTTPException(404, "This connection request has expired.")
    return ConsentInfo(name=pending.name, callback=str(pending.params.redirect_uri))


@router.post("/workspaces/{workspace_id}/agent-connections")
async def approve(
    body: AgentApproval, response: Response, access: WorkspaceAccess = Depends(owner), store: Store = Depends(get_store)
) -> str:
    """Consume the pending request only after verifying the chosen project and owner."""
    if body.project_id and not await store.projects.get(access.scope, body.project_id):
        raise HTTPException(404, "Project not found.")
    # An agent using the UI can delegate only its own permissions and reach.
    parent = access.connection
    if parent and not within_parent(parent, body.project_id, body.grants):
        raise HTTPException(403, "A new connection cannot exceed this connection's permissions.")
    pending = await store.agent_connections.request(body.ticket, consume=True)
    if not pending:
        raise HTTPException(404, "This connection request has expired.")
    key = KeyInfo(
        id=new_id("agent"),
        name=pending.name,
        workspace_id=access.scope.workspace_id,
        project_id=body.project_id,
        grants=body.grants,
        created_by=access.membership.user_id,
        expires_at=(
            min(parent.expires_at, now() + timedelta(days=body.expires_in_days))
            if parent
            else now() + timedelta(days=body.expires_in_days)
        ),
        parent_connection_id=parent.id if parent else None,
    )
    code = await store.agent_connections.approve(access.scope, key, pending)
    response.headers["Cache-Control"] = "no-store"
    return construct_redirect_uri(str(pending.params.redirect_uri), code=code, state=pending.params.state)


@router.get("/workspaces/{workspace_id}/agent-connections")
async def inventory(
    access: WorkspaceAccess = Depends(owner), store: Store = Depends(get_store), settings: Settings = Depends(get_settings)
) -> AgentInventory:
    """List the owner's connections without any redeemable credential."""
    return AgentInventory(
        endpoint=settings.resolved_public_origin + "/api/mcp",
        connections=await store.agent_connections.inventory(access.scope),
    )


@router.delete("/workspaces/{workspace_id}/agent-connections/{connection}", status_code=204)
async def revoke(connection: str, access: WorkspaceAccess = Depends(owner), store: Store = Depends(get_store)) -> Response:
    """Revocation ends token use and refresh on every server instance."""
    if not await store.agent_connections.revoke(access.scope, connection, access.membership.user_id):
        raise HTTPException(404, "Active connection not found.")
    return Response(status_code=204)
