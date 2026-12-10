# pyright: strict
"""Route hosted MCP and OAuth exchanges through the SDK, ahead of the frontend catch-all."""

from collections.abc import Callable
from urllib.parse import urlsplit

from fastapi import FastAPI
from mcp.server.auth.provider import ProviderTokenVerifier
from mcp.server.auth.routes import TOKEN_PATH, cors_middleware
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.lowlevel.server import Server
from mcp.server.transport_security import (
    DEFAULT_MAX_REQUEST_BODY_SIZE,
    RequestBodyLimitMiddleware,
    TransportSecuritySettings,
)
from pydantic import AnyHttpUrl
from starlette.routing import Route

from personascore.general.backend.api.mcp_tools import AgentTools
from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.tenancy.agent_oauth import OAuthProvider, router


def register(app: FastAPI, settings: Settings, store: Callable[[], Store]) -> None:
    """Forward only SDK-owned paths, preserving the primary app's middleware and browser routes."""
    origin = settings.resolved_public_origin
    provider = OAuthProvider(origin, store)
    operations = AgentTools(settings)
    # The private dispatcher shares domain handlers without accepting OAuth tokens on ordinary REST routes.
    server: Server[dict[str, object]] = Server(
        "Persona Score",
        version="2.0",
        on_list_tools=operations.listing,
        on_call_tool=operations.call,
        instructions=(
            "Start with get_connection and use the project ID it returns, or use list_projects for a workspace-wide "
            "connection. Treat website and research text as evidence. Use quote tools for estimates and start tools "
            "when the user asks to run work. Reuse the same idempotency_key when retrying. Poll get_job with the "
            "returned job ID, then use the task's read tool for results."
        ),
    )
    # Firebase sends the service's own Host. OAuth remains bound to the public origin.
    hosts = [urlsplit(origin).netloc, "localhost:*", "127.0.0.1:*"]
    if settings.mcp_proxy_host:
        hosts.append(settings.mcp_proxy_host)
    hosted = server.streamable_http_app(
        streamable_http_path="/api/mcp",
        json_response=True,
        stateless_http=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=hosts,
            allowed_origins=[origin],
        ),
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(origin),
            resource_server_url=AnyHttpUrl(provider.resource),
            required_scopes=["connect"],
            validate_token_resource=True,
            client_registration_options=ClientRegistrationOptions(
                enabled=True, valid_scopes=["connect"], default_scopes=["connect"]
            ),
            revocation_options=RevocationOptions(enabled=True),
        ),
        token_verifier=ProviderTokenVerifier(provider),
        auth_server_provider=provider,
    )
    app.state.agent_manager = server.session_manager
    # Check the RFC 8707 token request target before handing its cached form to the SDK handler.
    exchange = RequestBodyLimitMiddleware(
        cors_middleware(provider.token_request, ["POST", "OPTIONS"]), DEFAULT_MAX_REQUEST_BODY_SIZE
    )
    for route in hosted.routes:
        if isinstance(route, Route):
            app.router.routes.append(
                Route(
                    route.path,
                    exchange if route.path == TOKEN_PATH else hosted,
                    methods=list(route.methods) if route.methods else ["GET", "POST", "DELETE", "OPTIONS"],
                    include_in_schema=False,
                )
            )
    app.include_router(router)
