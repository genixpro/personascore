# pyright: strict
"""Shared public API conventions for grants, pagination, error responses and charge-safe retries."""

import hashlib
import json
import logging
from collections.abc import Awaitable, Callable, Coroutine
from time import monotonic
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import Depends, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, JsonValue, TypeAdapter

from personascore.general.backend.api.public_references import present
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import Grant, KeyInfo
from personascore.general.backend.store.references import reference, target
from personascore.general.backend.store.sids import storage_id_kind
from personascore.general.backend.store.wallet import BillingConflictError
from personascore.general.backend.tenancy.agent_access import mcp_connection
from personascore.general.backend.tenancy.api_keys import service_key
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.sids import SidKind

type RetryId = Annotated[
    UUID, Header(alias="Idempotency-Key", description="Reuse this UUID when retrying the same operation within 24 hours.")
]
type Limit = Annotated[int, Query(ge=1, le=100, description="Maximum records per page.")]
type Cursor = Annotated[str | None, Query(max_length=100, description="Pass next_cursor from the previous page.")]


class PublicError(BaseModel):
    """Actionable error with a request ID safe to share with support."""

    code: str = Field(description="Stable category for programmatic handling.", examples=["permission_denied"])
    detail: str = Field(description="What prevented the operation.")
    request_id: str = Field(description="The same identifier returned in X-Request-ID.")


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": PublicError, "description": description}
    for status, description in {
        401: "Supply an active API key.",
        403: "The key needs an additional permission.",
        404: "The resource is unavailable within this key's reach.",
        409: "Check current job, quote and idempotency state.",
        422: "Correct the request using the documented field types.",
        429: "Workspace request budget exhausted. Wait the seconds in Retry-After.",
    }.items()
}


def require_quote(quote_id: str | None) -> None:
    """REST requires prior approval. A verified MCP dispatch can price and reserve at submission."""
    if not quote_id and mcp_connection.get() is None:
        raise HTTPException(409, "Request a project quote and submit its ID to approve the charge.")


async def resolve_scorecard_revision_ids(store: Store, scope: ProjectScope, references: list[str]) -> list[str]:
    """Resolve published, exact scorecard revisions inside the authorized project."""
    ids: list[str] = []
    for revision in references:
        card_id = await target(store, scope, SidKind.scorecard, revision)
        if card_id is None:
            raise HTTPException(404, "Scorecard revision not found.")
        ids.append(card_id)
    return ids


def require(grant: Grant) -> Callable[..., Awaitable[KeyInfo]]:
    """Bind the required permission at registration, so authorization precedes receipt replay."""

    async def check(key: KeyInfo = Depends(service_key)) -> KeyInfo:
        if grant not in key.grants:
            raise HTTPException(403, f"This key needs the {grant} permission.")
        return key

    return check


class Page[T](BaseModel):
    """One page in stable resource-id order."""

    items: list[T] = Field(description="Records in this page.")
    next_cursor: str | None = Field(description="Cursor for the next page, or null at the end.")


async def once[T: BaseModel](
    store: Store,
    key: KeyInfo,
    request: Request,
    request_id: UUID | str,
    model: type[T],
    *,
    start: Callable[[], Awaitable[T]],
) -> T:
    """Replay only after the current requester has passed reach and grant checks."""
    body = await request.body()
    try:
        document: JsonValue = json.loads(body) if body else None
    except (ValueError, UnicodeDecodeError) as error:
        raise HTTPException(422, "A request body must be valid JSON.") from error
    # Old receipts fingerprinted database IDs. Resolve aliases before reconstructing that payload.
    project_scope = getattr(request.state, "sid_scope", None)
    if (
        isinstance(project_scope, ProjectScope)
        and isinstance(document, dict)
        and isinstance(pricing_target := document.get("pricing_target"), dict)
        and pricing_target.get("kind") == "persona_research"
        and isinstance(subject := pricing_target.get("persona_id"), str)
    ):
        pricing_target["persona_id"] = await target(store, project_scope, SidKind.persona, subject) or subject
    payload = [
        request.method,
        getattr(request.state, "legacy_path", request.url.path),
        sorted(request.query_params.multi_items()),
        document,
    ]
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    scope = WorkspaceScope(key.workspace_id)
    receipt = await store.api_requests.claim(scope, str(request_id), fingerprint)
    # A pending claim is never restarted because its effect may already have committed.
    if receipt:
        if receipt.fingerprint != fingerprint:
            raise HTTPException(409, "This Idempotency-Key was used for different input.")
        if receipt.result is None:
            raise HTTPException(
                409, "This request is still pending. Retry with the same Idempotency-Key.", headers={"Retry-After": "2"}
            )
        if receipt.error_status:
            raise HTTPException(receipt.error_status, receipt.result)
        return model.model_validate_json(receipt.result)
    # Publish the original result only after the owning request finishes the domain operation.
    try:
        result = await start()
    except (HTTPException, BillingConflictError) as error:
        status, message = (error.status_code, str(error.detail)) if isinstance(error, HTTPException) else (409, str(error))
        await store.api_requests.finish(scope, str(request_id), fingerprint, message, status)
        raise
    await store.api_requests.finish(scope, str(request_id), fingerprint, result.model_dump_json())
    return result


class PublicRoute(APIRoute):
    """Return a request identifier for support and machine-readable errors across the public surface."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        """Attach support metadata to successful and rejected requests."""
        handler = super().get_route_handler()
        shape = TypeAdapter(self.response_model).json_schema(mode="serialization") if self.response_model else {}

        async def dispatch(request: Request) -> Response:
            # Generate the support ID here so even an authentication refusal can be traced.
            started = monotonic()
            request_id = uuid4().hex
            try:
                response = await handler(request)
                if response.status_code < 300 and (scope := getattr(request.state, "sid_scope", None)):
                    response = await _public_response(request.state.sid_store, scope, shape, response)
            # Errors never enter the success projection, even when reached through a valid SID.
            except (RequestValidationError, HTTPException, BillingConflictError) as error:
                status, detail, headers = 422, "Check the request fields against the API reference.", None
                if isinstance(error, HTTPException):
                    status, detail, headers = error.status_code, str(error.detail), error.headers
                elif isinstance(error, BillingConflictError):
                    status, detail = 409, str(error)
                # Only stable categories form part of the machine-readable customer contract.
                codes = {
                    401: "invalid_key",
                    403: "permission_denied",
                    404: "not_found",
                    409: "conflict",
                    422: "invalid_request",
                    429: "rate_limited",
                }
                response = JSONResponse(
                    {"code": codes.get(status, "request_failed"), "detail": detail, "request_id": request_id},
                    status_code=status,
                    headers=headers,
                )
            # Only the route template and public identifiers belong in logs. Never record raw paths, headers or bodies.
            logging.getLogger(__name__).info(
                "public_api request_id=%s method=%s route=%s status=%d elapsed_ms=%d",
                request_id,
                request.method,
                self.path,
                response.status_code,
                round((monotonic() - started) * 1000),
            )
            response.headers["X-Request-ID"] = request_id
            response.headers["Cache-Control"] = "no-store"
            return response

        return dispatch


async def _public_response(
    store: Store, scope: WorkspaceScope | ProjectScope, shape: dict[str, Any], response: Response
) -> Response:
    """Project identities after domain validation and receipt persistence."""
    headers = dict(response.headers)
    if location := headers.get("location"):
        parts = location.split("/")
        for index, part in enumerate(parts):
            if kind := storage_id_kind(part):
                parts[index] = await reference(store, scope, kind, part)
        headers["location"] = "/".join(parts)
    # Rebuild JSON with a matching content length after projecting its typed fields.
    if shape and headers.get("content-type", "").startswith("application/json"):
        body = await present(store, scope, shape, json.loads(bytes(response.body)))
        headers.pop("content-length", None)
        return JSONResponse(body, response.status_code, headers, background=response.background)
    return response
