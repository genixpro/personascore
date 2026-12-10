# pyright: strict
"""Expose the domain-owned public operations through MCP while preserving their FastAPI validation and grants."""

import base64
import json
import logging
import re
from collections.abc import Awaitable, Callable
from functools import cache
from typing import Any, cast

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
from personascore.general.backend.api.public_contract import resolve_scorecard_revision_ids
from personascore.general.backend.api.public_references import schema_kind, schema_options
from personascore.general.backend.billing.judge_routes import router as judge_router
from personascore.general.backend.billing.routes import router as billing_router
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.references import reference, target
from personascore.general.backend.store.sids import storage_id_kind
from personascore.general.backend.store.teams import TeamError
from personascore.general.backend.store.wallet import BillingConflictError
from personascore.general.backend.tenancy.agent_access import mcp_connection, require_action
from personascore.general.backend.tenancy.agent_oauth import router as agent_router
from personascore.general.backend.tenancy.api_keys import charge_api_request, service_key
from personascore.general.backend.tenancy.api_keys import router as key_router
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.references import PATH_KINDS
from personascore.improvements.backend.routes import router as improvements_router
from personascore.ontology.backend.ids import id_pattern
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.sids import SidKind, parse_sid, sid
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
    await charge_api_request(store, settings, WorkspaceScope(key.workspace_id))
    return key


def result(data: dict[str, Any], *, error: bool = False) -> types.CallToolResult:
    """Legacy clients consume text while newer ones can use structuredContent directly."""
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(data))], structured_content=data, is_error=error
    )


async def resolve_input_references(
    schema: dict[str, Any],
    arguments: dict[str, JsonValue],
    resolve: Callable[[SidKind, str, bool], Awaitable[str]],
) -> dict[str, JsonValue]:
    """Translate semantic references only in fields declared as project resource IDs."""
    definitions = schema.get("$defs", {})

    async def visit(spec: dict[str, Any], value: JsonValue) -> JsonValue:
        for option in schema_options(spec, definitions):
            if isinstance(value, str) and (kind := schema_kind(option)) and value.startswith(f"{kind}:"):
                is_scorecard_family = option.get("pattern") == id_pattern("scl").pattern
                return await resolve(kind, value, is_scorecard_family)
            if isinstance(value, list) and "items" in option:
                return [await visit(option["items"], item) for item in cast("list[JsonValue]", value)]
            # A project persona and a shared listing have different reference fields.
            if isinstance(value, dict) and "properties" in option:
                fields = option["properties"]
                obj = cast("dict[str, JsonValue]", value)
                if (tag := fields.get("kind", {}).get("const")) and obj.get("kind") != tag:
                    continue
                return {name: await visit(fields.get(name, {}), item) for name, item in obj.items()}
        return cast("JsonValue", value)

    properties = schema["properties"]
    return {name: await visit(properties.get(name, {}), value) for name, value in arguments.items()}


async def app_project_scope(store: Store, key: KeyInfo, project_ref: str) -> ProjectScope:
    """Resolve an app tool's project inside the delegated reach."""
    scope = WorkspaceScope(key.workspace_id)
    project_id = await target(store, scope, SidKind.project, project_ref)
    project = await store.projects.get(scope, project_id) if project_id else None
    if project is None or key.project_id not in (None, project.id):
        raise HTTPException(404, "Project not found.")
    return project.scope


class AgentTools:
    """Dispatch fixed operations in process with the verified OAuth principal."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.api = FastAPI()
        self.api.dependency_overrides[get_settings] = lambda: settings
        self.api.include_router(project_picker)
        for router in PUBLIC:
            self.api.include_router(router)
        # The private dispatcher also mounts the app handlers for workflows beyond the public REST API.
        for router in (
            improvements_router,
            committee_router,
            directory_router,
            scorecard_router,
            persona_router,
            team_router,
            billing_router,
            judge_router,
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
            scope = WorkspaceScope(key.workspace_id)
            workspace = await reference(store, scope, SidKind.workspace, key.workspace_id)
            project = await reference(store, scope, SidKind.project, key.project_id) if key.project_id else None
            return result({"workspace_slug": workspace, "project_id": project, "grants": key.grants})
        # Only resolve a specific catalog entry. The caller never supplies a URL or HTTP method.
        operation = operations().get(params.name)
        if not operation:
            log.info("mcp_tool connection=%s outcome=unknown_tool", key.id)
            return result({"code": "unknown_tool", "detail": "Refresh the Persona Score tool list."}, error=True)
        # Run the MCP contract before translating to the shared domain handler.
        try:
            arguments = params.arguments or {}
            if operation.uses_app_route:
                arguments = await self.prepare_app_inputs(operation, key, arguments)
            supplied = operation.inputs.model_validate(arguments)
            args = supplied.model_dump(mode="json", exclude_unset=True)
        except ValidationError as error:
            log.info("mcp_tool connection=%s tool=%s outcome=invalid_input", key.id, operation.name)
            details = error.errors(include_url=False, include_context=False, include_input=False)
            return result({"code": "invalid_request", "detail": "Check the tool inputs.", "fields": details}, error=True)
        except HTTPException as error:
            return self.respond(operation, http_error(error))
        # Substitute only complete ID segments so inputs cannot switch the selected route.
        path = operation.path
        project_ref = args.get("project_id")
        for field in re.findall(r"{(\w+)}", path):
            input_name = "workspace_slug" if field == "workspace_id" else field
            value = args.pop(input_name, None)
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+(?::[a-z0-9-]+)?(?:@[1-9][0-9]*)?", value):
                return result({"code": "invalid_request", "detail": f"Invalid {input_name}."}, error=True)
            # Keep bare slugs from matching static routes such as personas/suggestions.
            kind = SidKind.scorecard if field == "scorecard_id" else PATH_KINDS.get(field)
            if kind not in (None, SidKind.workspace, SidKind.project) and storage_id_kind(value) != kind:
                parsed = parse_sid(value, kind)
                if parsed is None:
                    return result({"code": "not_found", "detail": f"No matching {kind}."}, error=True)
                value = sid(kind, *parsed)
            path = path.replace("{" + field + "}", value)
        response = await self.dispatch(operation, key, path, project_ref, args)
        log.info("mcp_tool connection=%s tool=%s status=%d", key.id, operation.name, response.status_code)
        # Quote tools return their submitted terms so the caller can copy them into the start tool.
        echoed = supplied.model_dump(mode="json", include=set(operation.echoed_fields))
        if operation.name == "begin_document_upload" and response.is_success:
            session = response.json()
            upload = session["document_id"]
            origin = self.settings.resolved_public_origin
            handoff = result(
                {
                    "document_id": session["document_id"],
                    "browser_url": f"{origin}/p/{project_ref}/scorecards?upload={upload}",
                }
            )
            handoff.meta = {"upload_url": session["upload_url"]}
            return handoff
        return self.respond(operation, response, echoed)

    def respond(
        self, operation: Operation, response: httpx.Response, echoed: dict[str, Any] | None = None
    ) -> types.CallToolResult:
        """Keep tool errors actionable and return PDF captures as embedded resources."""
        # Captures are binary MCP content. JSON operations retain the public API error details and support ID.
        if response.headers.get("content-type") == "application/pdf":
            content = types.BlobResourceContents(
                uri="file:///capture.pdf", mime_type="application/pdf", blob=base64.b64encode(response.content).decode()
            )
            return types.CallToolResult(content=[types.EmbeddedResource(type="resource", resource=content)])
        data: JsonValue = response.json() if response.content else {"success": True}
        answer = data if isinstance(data, dict) else {operation.response_list: data}
        if not response.is_error and echoed:
            answer.update(echoed)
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
        if not operation.uses_app_route and "idempotency_key" in args:
            headers["Idempotency-Key"] = str(args.pop("idempotency_key"))
        # This adapter splits the flat tool inputs into the existing handler arguments.
        body = {name: args.pop(name) for name in sorted(operation.body_fields & args.keys())}
        if operation.quote_action == "research":
            persona = (
                {"authoring_request_id": body.pop("request_id")}
                if operation.uses_app_route
                else {"persona_id": body.pop("persona_id")}
            )
            body["pricing_target"] = {"kind": "persona_research", **persona}
        elif operation.quote_action == "score":
            document = body.pop("document_id", None)
            scoring_input = (
                {"kind": "document", "document_id": document} if document else {"kind": "web", "url": body.pop("url", None)}
            )
            body["pricing_target"] = {"kind": "score_run", "scoring_input": scoring_input}
        # The scoring tools collect only the fields their selected input needs.
        if operation.name == "start_document_score":
            body["scoring_input"] = {"kind": "document", "document_id": body.pop("document_id")}
        elif operation.name == "start_website_score":
            body["scoring_input"] = {"kind": "web", "url": body.pop("url", None)}
        # An AI improvement accepts pinned revisions in MCP and uses their storage IDs in the app handler.
        try:
            if operation.resolve_scorecards and project_ref:
                store = await get_store()
                scope = await app_project_scope(store, key, project_ref)
                body["scorecard_revision_ids"] = await resolve_scorecard_revision_ids(
                    store, scope, body["scorecard_revision_ids"]
                )
            return await self.request(operation, key, path, args, body=body, headers=headers)
        except HTTPException as error:
            return http_error(error)

    async def prepare_app_inputs(
        self,
        operation: Operation,
        key: KeyInfo,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """Apply the workspace budget and tool grant before resolving project IDs."""
        store = await get_store()
        await charge_api_request(store, self.settings, WorkspaceScope(key.workspace_id))
        require_action(operation.method, operation.path, key)
        project_ref = arguments.get("project_id")
        if not isinstance(project_ref, str):
            return arguments
        scope: ProjectScope | None = None

        # Resolve the project only when there is a reference that needs translation.
        async def resolve(kind: SidKind, value: str, is_scorecard_family: bool) -> str:
            nonlocal scope
            if scope is None:
                scope = await app_project_scope(store, key, project_ref)
            if is_scorecard_family:
                # History follows the stable scorecard. Resolving a revision here would narrow the identifier contract.
                parsed = parse_sid(value, kind)
                resolved = await store.sids.resolve(scope, kind, parsed[0]) if parsed and parsed[1] is None else None
            else:
                resolved = await target(store, scope, kind, value)
            if resolved is None:
                raise HTTPException(404, f"No matching {kind} in this project.")
            return resolved

        return await resolve_input_references(operation.validation_schema, arguments, resolve)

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


def http_error(error: HTTPException) -> httpx.Response:
    """Use the same response adapter for failures before the internal HTTP call."""
    return httpx.Response(error.status_code, json={"detail": str(error.detail)}, headers=error.headers)
