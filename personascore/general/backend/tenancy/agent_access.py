# pyright: strict
"""Shared connection checks for delegated browser and API access."""

import logging
from collections.abc import Mapping
from contextvars import ContextVar

from fastapi import HTTPException, Request
from fastapi.routing import APIRoute

from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import AgentGrant, KeyInfo
from personascore.ontology.backend.scope import WorkspaceScope

BROWSER_COOKIE = "__session"
log = logging.getLogger(__name__)
mcp_connection: ContextVar[KeyInfo | None] = ContextVar("mcp_connection", default=None)
"""Principal bound only by the in-process tool dispatcher, never by HTTP headers."""

_P = "/api/projects/{project_id}"
_O = "/api/workspaces/{workspace_id}"

# A browser session reaches the real UI routes, but new routes must opt in to a grant.
_RIGHTS: Mapping[AgentGrant, tuple[tuple[str, str], ...]] = {
    "read": (
        ("GET", "/api/me"),
        ("GET", _O + "/address"),
        ("GET", _O + "/projects"),
        ("GET", _P),
        ("GET", _P + "/address"),
        ("GET", _P + "/product"),
        ("GET", _P + "/personas"),
        ("GET", _P + "/personas/suggestions"),
        ("GET", _P + "/personas/{persona_id}"),
        ("GET", _P + "/personas/{persona_id}/sharing"),
        ("GET", _P + "/committees"),
        ("GET", _P + "/committees/{committee_id}"),
        ("GET", _P + "/judges"),
        ("GET", _P + "/scorecards"),
        ("GET", _P + "/scorecards/templates"),
        ("GET", _P + "/scorecards/drafts/by-job/{job_id}"),
        ("GET", _P + "/scorecards/drafts/{draft_id}"),
        ("GET", _P + "/scorecards/{scorecard_id}"),
        ("GET", _P + "/scorecards/{scorecard_id}/revisions/{scorecard_revision_id}"),
        ("GET", _P + "/score-runs"),
        ("GET", _P + "/score-runs/{run_id}"),
        ("GET", _P + "/scoring-evidence/{evidence_id}/pdf"),
        ("GET", _P + "/score-runs/{run_id}/cover"),
        ("GET", _P + "/documents/{document_id}"),
        ("GET", _P + "/documents/{document_id}/original"),
        ("GET", _P + "/documents/{document_id}/cover"),
        ("GET", _P + "/improvement-loops"),
        ("GET", _P + "/content-formats"),
        ("GET", _P + "/content-formats/templates"),
        ("POST", _P + "/content-formats/check"),
        ("GET", _P + "/content-optimizations"),
        ("GET", _P + "/content-optimizations/{optimization_id}"),
        ("GET", "/api/persona-directory"),
        ("GET", "/api/persona-directory/{key}"),
    ),
    "write": (
        ("PUT", _P + "/product"),
        ("DELETE", _P + "/personas/{persona_id}"),
        ("POST", _P + "/personas/import/{key}"),
        ("POST", _P + "/personas/{persona_id}/sharing/{action}"),
        ("DELETE", _P + "/personas/{persona_id}/sharing/link"),
        ("POST", _P + "/committees"),
        ("PATCH", _P + "/committees/{committee_id}"),
        ("DELETE", _P + "/committees/{committee_id}"),
        ("POST", _P + "/scorecards"),
        ("POST", _P + "/scorecards/{scorecard_id}/revisions"),
        ("POST", _P + "/scorecards/{scorecard_id}/archive"),
        ("POST", _P + "/content-formats"),
        ("PUT", _P + "/content-formats/{format_id}"),
        ("DELETE", _P + "/content-formats/{format_id}"),
        ("POST", _P + "/improvement-loops/{loop_id}/decision"),
    ),
    "run": (
        ("POST", _P + "/product/analysis"),
        ("POST", _P + "/personas/suggestions"),
        ("POST", _P + "/personas/{persona_id}/research"),
        ("POST", _P + "/personas/wizard"),
        ("POST", _P + "/personas/{persona_id}/character"),
        ("POST", _P + "/scorecards/drafts"),
        ("POST", _P + "/scorecards/{card_id}/avatar"),
        ("POST", _P + "/billing/quote"),
        ("POST", _P + "/score-runs"),
        ("POST", _P + "/documents"),
        ("POST", _P + "/documents/handoff"),
        ("POST", _P + "/documents/{document_id}/complete"),
        ("POST", _P + "/documents/{document_id}/transfer"),
        ("PUT", _P + "/documents/{document_id}/content"),
        ("POST", _P + "/improvement-loops"),
        ("POST", _P + "/content-optimizations/quote"),
        ("POST", _P + "/content-optimizations"),
    ),
    "create_projects": (("POST", _O + "/projects"),),
    "team": (
        ("GET", "/api/persona-directory/review"),
        ("POST", "/api/persona-directory/review/{key}"),
        ("GET", _O + "/team"),
        ("PATCH", _O + "/team"),
        ("PATCH", _O + "/team/members/{user_id}"),
        ("DELETE", _O + "/team/members/{user_id}"),
        ("POST", _O + "/team/invitations"),
        ("DELETE", _O + "/team/invitations/{token}"),
    ),
    "billing": (("GET", _O + "/billing"), ("POST", _O + "/billing/checkout")),
    "credentials": (
        ("GET", "/api/agent-consent/{ticket}"),
        ("GET", _O + "/api-keys"),
        ("POST", _O + "/api-keys"),
        ("POST", _O + "/api-keys/{key_id}/rotate"),
        ("POST", _O + "/api-keys/deliveries"),
        ("POST", _O + "/api-keys/{key_id}/rotation-deliveries"),
        ("POST", _O + "/agent-connections"),
        ("DELETE", _O + "/api-keys/{key_id}"),
        ("GET", _O + "/agent-connections"),
        ("DELETE", _O + "/agent-connections/{connection}"),
    ),
}
_BOOTSTRAP = {"/api/me", _O + "/address", _P + "/address"}
_ACCESS: dict[tuple[str, str], AgentGrant] = {route: right for right, routes in _RIGHTS.items() for route in routes}


async def active_agent_owner(store: Store, key: KeyInfo, resource: str) -> bool:
    """Verify the owner and every active connection in the credential's authorization chain."""
    member = await store.memberships.get(key.workspace_id, key.created_by)
    if not member or member.role != "owner" or not await store.workspaces.get(key.workspace_id):
        return False
    # A child only lives as long as its whole chain, even if the owner's role has not changed.
    visited = {key.id}
    while parent_id := key.parent_connection_id:
        if parent_id in visited:
            return False
        visited.add(parent_id)
        parent = await store.agent_connections.active_grant(WorkspaceScope(key.workspace_id), parent_id, resource)
        if not parent or parent.created_by != key.created_by or not within_parent(parent, key.project_id, key.grants):
            return False
        key = parent
    return True


def within_parent(parent: KeyInfo, project_id: str | None, grants: list[AgentGrant]) -> bool:
    """Delegation cannot increase workspace reach or add a permission."""
    return parent.project_id in (None, project_id) and set(grants) <= set(parent.grants)


async def browser_connection(request: Request, settings: Settings, store: Store) -> KeyInfo:
    """Authenticate a delegated browser and apply the action's policy before domain code runs."""
    token = request.cookies.get(BROWSER_COOKIE, "")
    key = await store.agent_connections.delegated_grant("browser", token, settings.resolved_public_origin + "/api/mcp")
    if not key or not await active_agent_owner(store, key, settings.resolved_public_origin + "/api/mcp"):
        raise HTTPException(401, "The agent browser session expired. Reopen it from the connected client.")
    if request.method not in {"GET", "HEAD"} and request.headers.get("Origin") != settings.resolved_public_origin:
        raise HTTPException(403, "Use this agent session from the Persona Score app.")
    authorize_action(request, key, "browser")
    return key


def authorize_action(request: Request, key: KeyInfo, channel: str) -> None:
    """Use the same default-deny action policy for a browser and an in-process agent call."""
    route_entry = request.scope.get("route")
    route = route_entry.path if isinstance(route_entry, APIRoute) else ""
    require_action(request.method, route, key)
    log.info(
        "agent_action channel=%s connection=%s approver=%s method=%s route=%s",
        channel,
        key.id,
        key.created_by,
        request.method,
        route,
    )


def require_action(method: str, route: str, key: KeyInfo) -> None:
    """Check the grant for a registered route before reading its scoped inputs."""
    right = _ACCESS.get((method, route))
    # Identity and canonical addresses let an agent enter the UI even with only a workspace administration grant.
    bootstrap = method == "GET" and route in _BOOTSTRAP
    if not bootstrap and (right is None or right not in key.grants):
        raise HTTPException(403, "This agent connection does not allow this action.")
    # The wizard both writes a persona and starts a paid run.
    if route == _P + "/personas/wizard" and "write" not in key.grants:
        raise HTTPException(403, "Creating and researching a persona requires write and run permissions.")
