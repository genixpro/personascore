# pyright: strict
"""Authenticate users against the installation's operator-managed password store."""

import asyncio
import hashlib
import hmac
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.human_accounts import BrowserIdentity
from personascore.general.backend.tenancy.auth import HUMAN_COOKIE, get_store

router = APIRouter(prefix="/api/auth", tags=["authentication"])


def _derive(password: str, salt: bytes) -> str:
    """Derive the stored credential with a unique salt and a bounded memory cost."""
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024).hex()


async def set_password(store: Store, email: str, password: str, *, reset: bool) -> None:
    """Only the operator CLI can create or reset local accounts."""
    email = email.strip().casefold()
    if "@" not in email or len(email) > 254 or not 12 <= len(password) <= 1024:
        raise ValueError("Supply an email address and a password between 12 and 1024 characters.")
    salt = secrets.token_bytes(16)
    encoded = await asyncio.to_thread(_derive, password, salt)
    await store.human_accounts.save_password(email, f"{salt.hex()}.{encoded}", reset=reset)


class Login(BaseModel):
    """Local sign-in request."""

    email: str = Field(max_length=254, description="Operator-provisioned email address.")
    password: str = Field(max_length=1024, repr=False, description="Account password.")


async def signed_in(
    request: Request, store: Store, identity: BrowserIdentity, authority: str, generation: str = ""
) -> Response:
    """Deliver the session only to this browser origin."""
    token = await store.human_accounts.issue(identity, authority, generation)
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    response.set_cookie(
        HUMAN_COOKIE,
        token,
        secure=request.url.scheme == "https" or (get_settings().public_origin or "").startswith("https://"),
        httponly=True,
        samesite="strict",
        max_age=12 * 3600,
        path="/",
    )
    return response


@router.post("/login", status_code=204)
async def login(
    body: Login, request: Request, settings: Settings = Depends(get_settings), store: Store = Depends(get_store)
) -> Response:
    """Verify a password and establish a revocable browser session."""
    if settings.selected_auth_mode != "password":
        raise HTTPException(404)
    if not await store.human_accounts.allow_login(request.client.host if request.client else "unknown"):
        raise HTTPException(429, "Too many sign-in attempts. Try again in a minute.")
    email = body.email.strip().casefold()
    row = await store.human_accounts.password(email)
    # Run the same derivation for an unknown login, without revealing account existence.
    salt, expected = row[1].split(".") if row else ("00" * 16, "00" * 64)
    derived = await asyncio.to_thread(_derive, body.password, bytes.fromhex(salt))
    if not hmac.compare_digest(derived, expected) or not row:
        raise HTTPException(401, "Email or password incorrect.")
    return await signed_in(
        request, store, BrowserIdentity(user_id=row[0], email=email, email_verified=True), "local", row[2]
    )


@router.post("/logout", status_code=204)
async def logout(request: Request, store: Store = Depends(get_store)) -> Response:
    """Immediately revoke the supplied browser session."""
    if token := request.cookies.get(HUMAN_COOKIE):
        await store.human_accounts.revoke(token)
    response = Response(status_code=204)
    response.delete_cookie(HUMAN_COOKIE, path="/")
    return response
