# pyright: strict
"""Authenticate Firebase ID tokens from Google, Microsoft and email/password sign-ins."""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock
from typing import Annotated, cast

import httpx
from fastapi import Cookie, Depends, Header, HTTPException, Request
from google.auth import default as google_credentials  # pyright: ignore[reportUnknownVariableType]  # Google Auth factory is untyped
from google.auth import jwt
from google.auth.credentials import Credentials
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from pydantic import BaseModel, Field, ValidationError

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.users import UserRecord
from personascore.general.backend.tenancy.agent_access import (
    BROWSER_COOKIE,
    authorize_action,
    browser_connection,
    mcp_connection,
)

HUMAN_COOKIE = "pscore_human"


@dataclass
class User:
    """The caller of a request, taken from the verified token (or the local dev user). Routes authorize on `user_id`."""

    user_id: str
    email: str | None = None
    name: str | None = None
    email_verified: bool = False
    connection: KeyInfo | None = None
    auth_time: float | None = None
    cli_session: str | None = None
    browser_digest: str | None = None


def require_verified_email(user: User) -> str:
    """Refuse a caller whose sign-in carries an email that its provider has not verified, asking them to confirm it.

    Invitations to a workspace are addressed to an email, so they need proof that the caller owns that
    mailbox. Microsoft accounts usually reach Firebase with `email_verified` false until the person confirms the
    address by email link. Call this before looking anything up: the answer is then the same whether or not the
    workspace or invitation exists, so it reveals nothing, and the person learns the one step that unblocks them.
    """
    if not user.email or not user.email_verified:
        raise HTTPException(403, "Verify your email and sign in again to use this invitation.")
    return user.email


# The keys Firebase signs ID tokens with (what google.oauth2.id_token.verify_firebase_token uses).
FIREBASE_CERTS_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
# Module-level cache of the keys, shared by every request in this process. There is no lock: two requests racing
# past an expired cache both fetch, which is harmless.
_certs: dict[str, str] = {}
_certs_expire_at = 0.0  # time.monotonic() deadline, so a wall-clock jump can't stretch or cut the cache


async def _firebase_certs() -> dict[str, str]:
    """Google's current public keys, cached for as long as its Cache-Control header allows."""
    global _certs, _certs_expire_at
    if _certs and time.monotonic() < _certs_expire_at:
        return _certs
    # Google rotates the keys and says how long the current set is valid in Cache-Control; honouring it keeps a
    # key fetch off almost every request while still picking up a rotation in time.
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(FIREBASE_CERTS_URL)
        resp.raise_for_status()
    # Without a max-age, fall back to five minutes rather than refetching on every request.
    max_age = re.search(r"max-age=(\d+)", resp.headers.get("cache-control", ""))
    _certs, _certs_expire_at = resp.json(), time.monotonic() + (int(max_age.group(1)) if max_age else 300)
    return _certs


_credential_lock = Lock()


class _FirebaseAccount(BaseModel):
    """Only the fields needed to enforce Firebase account revocation."""

    firebase_uid: str = Field(alias="localId", description="UID in the configured Firebase project.")
    email: str | None = Field(default=None, description="Current primary account email.")
    email_verified: bool = Field(default=False, alias="emailVerified", description="Current verified-email status.")
    name: str | None = Field(default=None, alias="displayName", description="Current account display name.")
    disabled: bool = Field(default=False, description="Whether the account is disabled.")
    valid_since: int = Field(default=0, alias="validSince", description="Session cutoff in Unix seconds.")


class _FirebaseAccounts(BaseModel):
    """The project-scoped Identity Platform accounts lookup response."""

    users: list[_FirebaseAccount] = Field(default_factory=list, description="Accounts matching the requested UID.")


@lru_cache
def _firebase_credentials() -> Credentials:
    """Keep a refreshable, application-default access token for Google APIs."""
    credential, _ = google_credentials(scopes=["https://www.googleapis.com/auth/identitytoolkit"])  # pyright: ignore[reportUnknownVariableType]  # Google Auth factory is untyped
    return cast("Credentials", credential)


def _firebase_headers(url: str) -> dict[str, str]:
    """Refresh the shared credential only when needed, with refresh serialized across requests."""
    headers: dict[str, str] = {}
    with _credential_lock:
        _firebase_credentials().before_request(GoogleRequest(), "POST", url, headers)  # pyright: ignore[reportUnknownMemberType]  # Google Auth transport is untyped
    return headers


async def _lookup_firebase_account(uid: str, project: str) -> _FirebaseAccount | None:
    """Look up the signed UID with the runtime account's read-only access to Identity Platform."""
    url = f"https://identitytoolkit.googleapis.com/v1/projects/{project}/accounts:lookup"
    headers = await asyncio.to_thread(_firebase_headers, url)
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.post(url, headers=headers, json={"localId": [uid]})
        response.raise_for_status()
    accounts = _FirebaseAccounts.model_validate_json(response.content).users
    return next((account for account in accounts if account.firebase_uid == uid), None)


async def _active_account(uid: str, auth_time: int | float, project: str) -> _FirebaseAccount:
    """Check Firebase's revocation state, which is unavailable in the signed token itself."""
    try:
        account = await _lookup_firebase_account(uid, project)
    except (GoogleAuthError, httpx.HTTPError, ValidationError) as e:
        raise HTTPException(503, "Could not check your sign-in. Try again.") from e
    # Compare to the original sign-in. Refreshing a token can change iat without creating a new session.
    if account is None or account.firebase_uid != uid or account.disabled or auth_time < account.valid_since:
        raise HTTPException(401, "Your sign-in has expired. Sign in again.")

    return account


async def get_store() -> Store:
    """The FastAPI dependency that hands each request a `Store` (the route tests override it with their own)."""
    # Async so that FastAPI calls it on the event loop, which the database client is bound to.
    return Store()


async def current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> User:
    """Authenticate the session; an agent cookie can never fall back to a human identity."""
    if connection := mcp_connection.get():
        authorize_action(request, connection, "mcp")
        return User(user_id=connection.created_by, name=connection.name, connection=connection)
    if request.cookies.get(BROWSER_COOKIE, "").startswith("psb."):
        connection = await browser_connection(request, settings, store)
        return User(user_id=connection.created_by, name=connection.name, connection=connection)
    # A terminal bearer must resolve its own live session, including on a development installation.
    if authorization and authorization.lower().startswith("bearer pscli."):
        return await _terminal_user(authorization, settings, store)
    return await human_user(authorization, settings, store, request.cookies.get(HUMAN_COOKIE))


async def _terminal_user(authorization: str, settings: Settings, store: Store) -> User:
    """Use the approving authority to verify the terminal's current account."""
    identity = await store.cli_sessions.identity(authorization.split(" ", 1)[1], settings.resolved_public_origin)
    if identity is None:
        raise HTTPException(401, "Your terminal session has expired. Run pscore login.")
    if email := settings.shared_email:
        if identity.user_id == f"dev:{email}":
            return User(identity.user_id, email, "Local developer", True, cli_session=identity.id)
        raise HTTPException(401, "Terminal account changed.")
    # Installation terminals inherit the revocation and expiry of the browser that approved them.
    if identity.browser_digest or settings.selected_auth_mode in ("password", "oidc"):
        approved = await store.human_accounts.resolve_digest(identity.browser_digest or "", settings.human_authority)
        if not approved or approved.user_id != identity.user_id or settings.selected_auth_mode not in ("oidc", "password"):
            raise HTTPException(401, "Sign in and approve this terminal again.")
        return User(approved.user_id, approved.email, email_verified=approved.email_verified, cli_session=identity.id)
    # Recheck the human account and its session cutoff before using live membership permissions.
    if not settings.gcp_project:
        raise HTTPException(503, "Firebase authentication is unavailable.")
    account = await _active_account(identity.user_id, identity.auth_time, settings.gcp_project)
    return User(account.firebase_uid, account.email, account.name, account.email_verified, cli_session=identity.id)


async def human_user(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
    session: Annotated[str | None, Cookie(alias=HUMAN_COOKIE)] = None,
) -> User:
    """The FastAPI dependency that authenticates a request and records the user as seen.

    Raises 401 with a message the web app shows as-is when the header is missing or the token does not verify.
    """
    # Local shortcut: act as AUTH_DEV_USER with no token. Requiring `env == "local"` too means the setting alone
    # can never switch sign-in off in the cloud. The `dev:` prefix keeps the uid apart from real Firebase uids.
    if authorization and authorization.lower().startswith(("bearer psk.", "bearer psr.", "bearer pscli.")):
        raise HTTPException(401, "Use your human account for this operation.")
    if email := settings.shared_email:
        return User(user_id=f"dev:{email}", email=email, name="Local developer", email_verified=True, auth_time=time.time())
    # Operator-managed sessions are resolved only by their original identity authority.
    if settings.selected_auth_mode in ("password", "oidc"):
        identity = await store.human_accounts.resolve(session, settings.human_authority) if session else None
        if identity is None:
            raise HTTPException(401, "Sign in to continue.")
        await store.users.record_seen(UserRecord(id=identity.user_id, email=identity.email))
        return User(
            user_id=identity.user_id,
            email=identity.email,
            email_verified=identity.email_verified,
            auth_time=time.time(),
            browser_digest=hashlib.sha256((session or "").encode()).hexdigest(),
        )
    return await _firebase_user(authorization, settings, store)


async def _firebase_user(authorization: str | None, settings: Settings, store: Store) -> User:
    """Verify Firebase identity and password-session revocation against its configured project."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in to continue.")
    token = authorization.split(" ", 1)[1].strip()
    # google.auth.jwt.decode checks the signature against the keys, the issued-at and expiry times and the
    # audience. A Firebase ID token's audience is the Firebase project id, which is our GCP project.
    if not settings.gcp_project:
        raise HTTPException(503, "Set GCP_PROJECT to configure Firebase authentication.")
    try:
        claims = jwt.decode(token, certs=await _firebase_certs(), audience=settings.gcp_project)  # pyright: ignore[reportUnknownMemberType]  # google-auth ships no types for jwt
    except Exception as e:
        # Any decode failure (expired, bad signature, wrong audience) gets one message, because the user's remedy
        # is the same for all of them: sign in again.
        raise HTTPException(401, "Your sign-in has expired. Sign in again.") from e
    if not claims or not claims.get("sub"):
        raise HTTPException(401, "Your sign-in could not be verified.")
    # decode does not check these two; Firebase's rules for verifying an ID token with a JWT library require both
    # (https://firebase.google.com/docs/auth/admin/verify-id-tokens). The issuer pins the token to this project's
    # Firebase rather than any Google-signed token for the same audience; auth_time must be a past sign-in.
    if claims.get("iss") != f"https://securetoken.google.com/{settings.gcp_project}":
        raise HTTPException(401, "Your sign-in could not be verified.")
    auth_time = claims.get("auth_time")
    if not isinstance(auth_time, int | float) or auth_time > time.time():
        raise HTTPException(401, "Your sign-in could not be verified.")
    # Tenant-local UIDs can coincide with default-project UIDs. Team stays gated until federation is verified.
    provider: object = claims.get("firebase", {})
    if not isinstance(provider, dict) or cast("dict[str, object]", provider).get("tenant"):
        raise HTTPException(403, "This Team tenant is not enabled.")
    if cast("dict[str, object]", provider).get("sign_in_provider") == "password":
        if not claims.get("email") or claims.get("email_verified") is not True:
            raise HTTPException(403, "Verify your email before using Persona Score.")
        await _active_account(claims["sub"], auth_time, settings.gcp_project)
    # An invitation addressed to an email needs proof of mailbox ownership as well as a valid UID.
    user = User(
        user_id=claims["sub"],
        auth_time=auth_time,
        email=claims.get("email"),
        name=claims.get("name"),
        email_verified=claims.get("email_verified") is True,
    )
    # Only authenticated Firebase users reach this upsert; the dev shortcut above returns first, so the `users`
    # collection never holds `dev:` uids. It is a record of who uses the app, not an access list: nothing in the
    # app reads it back (store/users.py).
    await store.users.record_seen(UserRecord(id=user.user_id, email=user.email, name=user.name))
    return user
