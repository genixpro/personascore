# pyright: strict
"""Expose the domain-owned public operations through MCP while preserving their FastAPI validation and grants."""

import base64
import json
import logging
import re
from functools import cache
from typing import Any

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from mcp import types
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.context import ServerRequestContext
from pydantic import JsonValue, ValidationError

from personascore.general.backend.api.developers import PUBLIC
from personascore.general.backend.api.mcp_app_catalog import app_operations
from personascore.general.backend.api.mcp_catalog import ConnectionOut, Inputs, Operation, output_schema
from personascore.general.backend.api.mcp_catalog import operations as rest_operations
from personascore.general.backend.api.public_contract import resolve_scorecard_ids
from personascore.general.backend.billing.routes import router as billing_router
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.references import reference, target
from personascore.general.backend.store.teams import TeamError
from personascore.general.backend.store.wallet import BillingConflictError
from personascore.general.backend.tenancy.agent_access import mcp_connection
from personascore.general.backend.tenancy.agent_oauth import router as agent_router
from personascore.general.backend.tenancy.api_keys import charge_api_request, service_key
from personascore.general.backend.tenancy.api_keys import router as key_router
from personascore.general.backend.tenancy.auth import get_store
from personascore.ontology.backend.scope import OrgScope, ProjectScope
from personascore.ontology.backend.sids import SidKind
from personascore.optimizer.backend.routes import router as optimizer_router
from personascore.personas.backend.committee_routes import router as committee_router
from personascore.personas.backend.directory import router as directory_router
from personascore.personas.backend.routes import router as persona_router
from personascore.scorecards.backend.routes import router as scorecard_router
from personascore.workspace.backend.agent_projects import router as project_picker
from personascore.workspace.backend.team import router as team_router

log = logging.getLogger(__name__)


@cache
def operations() -> dict[str, Operation]:
    """Join the explicit MCP catalogs without discovering tools from HTTP schemas."""
    return rest_operations() | {tool.name: tool for tool in app_operations()}


async def _app_error(_request: Request, error: Exception) -> JSONResponse:
    """Preserve actionable domain errors in the in-process HTTP adapter."""
    status = error.status if isinstance(error, TeamError) else 409
    return JSONResponse({"detail": str(error)}, status_code=status)


def principal() -> KeyInfo:
    """Read the verified per-request identity from the SDK middleware."""
    token = get_access_token()
    if not token or not token.claims:
        raise HTTPException(401, "Connect your agent to Persona Score.")
    return KeyInfo.model_validate(token.claims)


async def budget(store: Store = Depends(get_store), settings: Settings = Depends(get_settings)) -> KeyInfo:
    """Charge the same workspace request budget used by API keys."""
    key = principal()
    await charge_api_request(store, settings, OrgScope(key.org_id))
    return key


def result(data: dict[str, Any], *, error: bool = False) -> types.CallToolResult:
    """Legacy clients consume text while newer ones can use structuredContent directly."""
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(data))], structured_content=data, is_error=error
    )


class AgentTools:
    """Dispatch fixed operations in process with the verified OAuth principal."""

    def __init__(self) -> None:
        self.api = FastAPI()
        self.api.include_router(project_picker)
        for router in PUBLIC:
            self.api.include_router(router)
        for router in (
            optimizer_router,
            committee_router,
            directory_router,
            scorecard_router,
            persona_router,
            team_router,
            billing_router,
            key_router,
            agent_router,
        ):
            self.api.include_router(router)
        self.api.add_exception_handler(TeamError, _app_error)
        self.api.add_exception_handler(BillingConflictError, _app_error)
        self.api.dependency_overrides[service_key] = budget

    async def listing(
        self, _ctx: ServerRequestContext[dict[str, object]], _params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        """Expose a discoverable starting point alongside the typed project operations."""
        context = types.Tool(
            name="get_connection",
            title="Get connection permissions",
            description="Get your workspace slug, project slug and permissions. Start here.",
            input_schema=Inputs.model_json_schema(),
            output_schema=output_schema(ConnectionOut),
            annotations=types.ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False),
            _meta={"securitySchemes": [{"type": "oauth2", "scopes": ["connect"]}]},
        )
        return types.ListToolsResult(tools=[context, *(op.tool for op in operations().values())])

    async def call(
        self, _ctx: ServerRequestContext[dict[str, object]], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        """Build the specific operation's request without accepting arbitrary URLs, paths or headers."""
        key = principal()
        # Connection discovery is always available to an authenticated caller.
        if params.name == "get_connection":
            if params.arguments:
                return result({"code": "invalid_request", "detail": "get_connection takes no arguments."}, error=True)
            store = await get_store()
            scope = OrgScope(key.org_id)
            workspace = await reference(store, scope, SidKind.workspace, key.org_id)
            project = await reference(store, scope, SidKind.project, key.project_id) if key.project_id else None
            return result({"org_id": workspace, "project_id": project, "grants": key.grants})
        # Only resolve a specific catalog entry. The caller never supplies a URL or HTTP method.
        operation = operations().get(params.name)
        if not operation:
            log.info("mcp_tool connection=%s outcome=unknown_tool", key.id)
            return result({"code": "unknown_tool", "detail": "Refresh the Persona Score tool list."}, error=True)
        # Run the MCP contract before translating to the shared domain handler.
        try:
            supplied = operation.inputs.model_validate(params.arguments or {})
            args = supplied.model_dump(mode="json", exclude_unset=True)
        except ValidationError as error:
            log.info("mcp_tool connection=%s tool=%s outcome=invalid_input", key.id, operation.name)
            details = error.errors(include_url=False, include_context=False, include_input=False)
            return result({"code": "invalid_request", "detail": "Check the tool inputs.", "fields": details}, error=True)
        # Substitute only complete ID segments so inputs cannot switch the selected route.
        path = operation.path
        project_ref = args.get("project_id")
        for field in re.findall(r"{(\w+)}", path):
            value = args.pop(field, None)
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+(?::[a-z0-9-]+)?(?:@[1-9][0-9]*)?", value):
                return result({"detail": f"Invalid {field}."}, error=True)
            path = path.replace("{" + field + "}", value)
        response = await self.dispatch(operation, key, path, project_ref, args)
        log.info("mcp_tool connection=%s tool=%s status=%d", key.id, operation.name, response.status_code)
        # Captures are binary MCP content. JSON operations retain the public API error details and support ID.
        if response.headers.get("content-type") == "application/pdf":
            content = types.BlobResourceContents(
                uri="file:///capture.pdf", mime_type="application/pdf", blob=base64.b64encode(response.content).decode()
            )
            return types.CallToolResult(content=[types.EmbeddedResource(type="resource", resource=content)])
        data: JsonValue = response.json() if response.content else {"success": True}
        answer = data if isinstance(data, dict) else {operation.response_list: data}
        if not response.is_error and operation.echoed_fields:
            answer.update(supplied.model_dump(mode="json", include=set(operation.echoed_fields)))
        # App routes use FastAPI errors; keep the same stable codes as public domain routes.
        if response.is_error and "code" not in answer:
            answer["code"] = {
                401: "unauthorized",
                403: "permission_denied",
                404: "not_found",
                409: "conflict",
                422: "invalid_request",
                429: "rate_limited",
            }.get(response.status_code, "request_failed")
        if delay := response.headers.get("Retry-After"):
            answer["retry_after_seconds"] = int(delay)
        return result(answer, error=response.is_error)

    async def dispatch(
        self,
        operation: Operation,
        key: KeyInfo,
        path: str,
        project_ref: str | None,
        args: dict[str, Any],
    ) -> httpx.Response:
        """Adapt arguments once, then run the same domain authorization and action as the other surfaces."""
        headers: dict[str, str] = {}
        if not operation.uses_app_route and "request_id" in args:
            headers["Idempotency-Key"] = str(args.pop("request_id"))
        # This adapter splits the flat tool inputs into the existing handler arguments.
        body = {name: args.pop(name) for name in sorted(operation.body_fields & args.keys())}
        if operation.quote_action:
            body["action"] = operation.quote_action
            body["subject"] = body.pop("persona_id" if operation.quote_action == "research" else "url", None)
        try:
            if operation.uses_app_route:
                await self.prepare_app_call(operation, key, project_ref, body)
            return await self.request(operation, key, path, args, body=body, headers=headers)
        except HTTPException as error:
            return httpx.Response(error.status_code, json={"detail": str(error.detail)}, headers=error.headers)

    async def prepare_app_call(
        self,
        operation: Operation,
        key: KeyInfo,
        project_ref: str | None,
        body: dict[str, Any],
    ) -> None:
        """Resolve the selected revisions only inside the verified project."""
        store = await get_store()
        scope = OrgScope(key.org_id)
        await charge_api_request(store, get_settings(), scope)
        # Most request fields use the app shape directly. Optimization needs immutable revision IDs.
        if not operation.resolve_scorecards or not project_ref:
            return
        project_id = await target(store, scope, SidKind.project, project_ref)
        project = await store.projects.get(scope, project_id) if project_id else None
        if project is None or key.project_id not in (None, project.id):
            raise HTTPException(404, "Project not found.")
        if "run" not in key.grants:
            raise HTTPException(403, "Running optimizations requires run permission.")
        body["scorecard_ids"] = await resolve_scorecard_ids(
            store, ProjectScope(key.org_id, project.id), body["scorecard_ids"]
        )

    async def request(
        self,
        operation: Operation,
        key: KeyInfo,
        path: str,
        args: dict[str, Any],
        *,
        body: dict[str, Any],
        headers: dict[str, str],
    ) -> httpx.Response:
        """Pass the principal through in-process context, never through a network header."""
        connection = mcp_connection.set(key)
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.api), base_url="http://persona.internal"
            ) as client:
                return await client.request(
                    operation.method,
                    path,
                    params={k: str(v) for k, v in args.items() if v is not None},
                    json=body if operation.body_fields else None,
                    headers=headers,
                )
        finally:
            mcp_connection.reset(connection)
