# pyright: strict
"""Authorization-code sign-in for a single operator-configured OpenID Connect issuer."""

import hashlib
from typing import Protocol, cast
from urllib.parse import urlsplit

from authlib.integrations.base_client.errors import OAuthError
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from starlette.middleware.sessions import SessionMiddleware

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.human_accounts import BrowserIdentity
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.installation_auth import signed_in

router = APIRouter(prefix="/api/auth/oidc", tags=["authentication"])
CALLBACK = "/api/auth/oidc/callback"


class _Client(Protocol):
    """The two Authlib operations needed by the interactive browser flow."""

    async def authorize_redirect(self, request: Request, redirect_uri: str) -> Response: ...
    async def authorize_access_token(self, request: Request) -> dict[str, object]: ...


def configure_oidc(app: FastAPI, settings: Settings) -> None:
    """Keep state, nonce and the PKCE verifier in a short-lived signed HttpOnly cookie."""
    issuer = urlsplit(settings.oidc_issuer)
    if issuer.scheme != "https" or not issuer.hostname or issuer.query or issuer.fragment:
        raise ValueError("Set OIDC_ISSUER to the provider's HTTPS issuer.")
    if not settings.oidc_client_id or len(settings.oidc_session_key) < 32:
        raise ValueError("Configure OIDC_CLIENT_ID and a random OIDC_SESSION_KEY of at least 32 characters.")
    # Require a canonical origin so Host and forwarding headers cannot choose the callback.
    if not settings.mcp_origin:
        raise ValueError("Set MCP_ORIGIN to the canonical origin for OIDC callbacks.")
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.oidc_session_key,
        session_cookie="pscore_oidc",
        max_age=600,
        same_site="lax",
        https_only=settings.agent_origin.startswith("https://"),
    )
    oauth = OAuth()
    app.state.oidc_client = oauth.register(  # pyright: ignore[reportUnknownMemberType]
        name="installation",
        client_id=settings.oidc_client_id,
        client_secret=settings.oidc_client_secret or None,
        server_metadata_url=settings.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration",
        client_kwargs={
            "scope": "openid email",
            "code_challenge_method": "S256",
            "token_endpoint_auth_method": "client_secret_basic" if settings.oidc_client_secret else "none",
        },
    )
    app.include_router(router)


@router.get("/start")
async def start(request: Request, settings: Settings = Depends(get_settings)) -> Response:
    """Send the browser to the installation's configured provider."""
    client = cast("_Client", request.app.state.oidc_client)
    return await client.authorize_redirect(request, settings.agent_origin + CALLBACK)


@router.get("/callback")
async def callback(
    request: Request, settings: Settings = Depends(get_settings), store: Store = Depends(get_store)
) -> Response:
    """Authlib verifies state, nonce, signature, audience and expiry before exposing userinfo."""
    client = cast("_Client", request.app.state.oidc_client)
    try:
        token = await client.authorize_access_token(request)
    except OAuthError as exc:
        raise HTTPException(401, "Sign-in could not be verified.") from exc
    raw = token.get("userinfo")
    if not isinstance(raw, dict):
        raise HTTPException(401, "The provider did not return a verified identity.")
    claims = cast("dict[str, object]", raw)
    # A verified mailbox may be used for invitations, but only issuer and subject define the user.
    subject, email = claims.get("sub"), claims.get("email")
    if claims.get("iss") != settings.oidc_issuer or not isinstance(subject, str) or not subject:
        raise HTTPException(401, "The identity does not belong to the configured issuer.")
    digest = hashlib.sha256((settings.oidc_issuer + "\0" + subject).encode()).hexdigest()
    identity = BrowserIdentity(
        uid=f"oidc:{digest}",
        email=email if isinstance(email, str) else None,
        email_verified=claims.get("email_verified") is True,
    )
    response = await signed_in(request, store, identity, settings.human_authority)
    response.status_code = 303
    response.headers["location"] = "/"
    return response
