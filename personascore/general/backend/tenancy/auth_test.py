"""Sign-in: which verified Firebase ID tokens `current_user` accepts.

The signature, expiry and audience checks belong to google.auth.jwt.decode and are not retested here; decode is
replaced with a fake that returns the claims under test, so these tests pin the checks auth.py adds on top.
"""

from __future__ import annotations

import time
from typing import Any

import httpx
import pytest
from fastapi import HTTPException

from personascore.general.backend.config import Settings
from personascore.general.backend.tenancy import auth

# current_user with jwt.decode and the store faked: no database, no network (AGENTS.md).
pytestmark = pytest.mark.unit

PROJECT = "personascore-test"


class _Users:
    """Stands in for store.users: records who was seen, without a database."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    async def record_seen(self, user: Any) -> None:
        self.seen.append(user.id)


class _Store:
    """The slice of Store that current_user uses."""

    def __init__(self) -> None:
        self.users = _Users()


def _claims(**overrides: Any) -> dict[str, Any]:
    """The claims of a valid Firebase ID token for PROJECT, with `overrides` applied (None removes a claim)."""
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": f"https://securetoken.google.com/{PROJECT}",
        "aud": PROJECT,
        "sub": "uid-1",
        "auth_time": now - 60,
        "iat": now - 30,
        "exp": now + 3600,
        "email": "a@example.com",
    }
    claims.update(overrides)
    return {k: v for k, v in claims.items() if v is not None}


async def _call(monkeypatch: pytest.MonkeyPatch, claims: dict[str, Any]) -> auth.User:
    """Run current_user against a token whose verified claims are `claims`."""

    async def certs() -> dict[str, str]:
        return {}

    monkeypatch.setattr(auth, "_firebase_certs", certs)
    monkeypatch.setattr(auth.jwt, "decode", lambda *_a, **_k: claims)
    settings = Settings(runtime_environment="cloud", gcp_project=PROJECT, auth_dev_user=None)
    return await auth.human_user(authorization="Bearer t", settings=settings, store=_Store())  # type: ignore[arg-type]


async def test_a_valid_token_signs_the_user_in(monkeypatch: pytest.MonkeyPatch):
    """A token issued by this project's Firebase, after a real sign-in, gives the user its uid."""
    user = await _call(monkeypatch, _claims())
    assert user.user_id == "uid-1", f"expected uid-1 from the token's sub claim, got {user.user_id!r}"


@pytest.mark.parametrize(
    ("overrides", "why"),
    [
        ({"iss": "https://securetoken.google.com/another-project"}, "issued by another project"),
        ({"iss": "https://accounts.google.com"}, "issued by plain Google sign-in, not Firebase"),
        ({"iss": None}, "no issuer"),
        ({"auth_time": None}, "no sign-in time"),
        ({"auth_time": int(time.time()) + 3600}, "a sign-in time in the future"),
    ],
)
async def test_tokens_firebase_says_to_reject_are_refused(monkeypatch: pytest.MonkeyPatch, overrides, why):
    """Firebase's verification rules: `iss` must be this project's securetoken issuer, `auth_time` in the past.

    https://firebase.google.com/docs/auth/admin/verify-id-tokens#verify_id_tokens_using_a_third-party_jwt_library
    """
    with pytest.raises(HTTPException) as caught:
        await _call(monkeypatch, _claims(**overrides))
    assert caught.value.status_code == 401, f"expected 401 for a token with {why}, got {caught.value.status_code}"


async def test_a_signed_in_user_is_recorded_as_seen(monkeypatch: pytest.MonkeyPatch):
    """Every verified request records its user, with the token's email and name, in the users collection."""
    store = _Store()

    async def certs() -> dict[str, str]:
        return {}

    monkeypatch.setattr(auth, "_firebase_certs", certs)
    monkeypatch.setattr(auth.jwt, "decode", lambda *_a, **_k: _claims(name="Ada"))
    settings = Settings(runtime_environment="cloud", gcp_project=PROJECT, auth_dev_user=None)
    user = await auth.human_user(authorization="Bearer t", settings=settings, store=store)  # type: ignore[arg-type]
    assert (user.email, user.name) == ("a@example.com", "Ada"), f"email and name come from the token, got {user}"
    assert store.users.seen == ["uid-1"], f"expected uid-1 recorded as seen once, got {store.users.seen}"


@pytest.mark.parametrize(
    ("header", "why"),
    [(None, "no Authorization header"), ("", "an empty header"), ("Basic dXNlcjpwdw==", "a non-bearer scheme")],
)
async def test_a_request_without_a_bearer_token_is_asked_to_sign_in(monkeypatch: pytest.MonkeyPatch, header, why):
    """With no bearer token there is nothing to verify: 401 "Sign in to continue." and nobody is recorded."""

    def never(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise AssertionError("decode must not be reached without a bearer token")

    monkeypatch.setattr(auth.jwt, "decode", never)
    store = _Store()
    settings = Settings(runtime_environment="cloud", gcp_project=PROJECT, auth_dev_user=None)
    with pytest.raises(HTTPException) as caught:
        await auth.human_user(authorization=header, settings=settings, store=store)  # type: ignore[arg-type]
    assert (caught.value.status_code, caught.value.detail) == (401, "Sign in to continue."), (
        f"expected 401 'Sign in to continue.' for {why}, got {caught.value.status_code} {caught.value.detail!r}"
    )
    assert store.users.seen == [], f"no user may be recorded for {why}, got {store.users.seen}"


async def test_the_bearer_scheme_is_case_insensitive_and_the_token_is_trimmed(monkeypatch: pytest.MonkeyPatch):
    """`bearer  <token> ` is accepted (HTTP auth schemes are case-insensitive) and decode sees the bare token."""
    seen: list[str] = []

    async def certs() -> dict[str, str]:
        return {}

    def decode(token: str, **_k: Any) -> dict[str, Any]:
        seen.append(token)
        return _claims()

    monkeypatch.setattr(auth, "_firebase_certs", certs)
    monkeypatch.setattr(auth.jwt, "decode", decode)
    settings = Settings(runtime_environment="cloud", gcp_project=PROJECT, auth_dev_user=None)
    await auth.human_user(authorization="bearer  tok123 ", settings=settings, store=_Store())  # type: ignore[arg-type]
    assert seen == ["tok123"], f"decode must get the token without scheme or spaces, got {seen}"


async def test_a_token_that_fails_to_decode_is_refused_as_expired(monkeypatch: pytest.MonkeyPatch):
    """Any decode failure (expired, bad signature, wrong audience) is one 401 asking the user to sign in again."""

    async def certs() -> dict[str, str]:
        return {}

    def decode(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise ValueError("Token expired")

    monkeypatch.setattr(auth, "_firebase_certs", certs)
    monkeypatch.setattr(auth.jwt, "decode", decode)
    store = _Store()
    settings = Settings(runtime_environment="cloud", gcp_project=PROJECT, auth_dev_user=None)
    with pytest.raises(HTTPException) as caught:
        await auth.human_user(authorization="Bearer t", settings=settings, store=store)  # type: ignore[arg-type]
    assert (caught.value.status_code, caught.value.detail) == (401, "Your sign-in has expired. Sign in again."), (
        f"a token that does not decode must get the sign-in-again 401, got {caught.value.status_code} "
        f"{caught.value.detail!r}"
    )
    assert store.users.seen == [], f"a refused token must not record a user, got {store.users.seen}"


@pytest.mark.parametrize(("claims", "why"), [({}, "no claims at all"), (None, "claims without a subject")])
async def test_a_token_without_a_subject_is_refused(monkeypatch: pytest.MonkeyPatch, claims, why):
    """A token that decodes but names no user (`sub`) cannot sign anyone in."""
    decoded = claims if claims is not None else _claims(sub=None)
    with pytest.raises(HTTPException) as caught:
        await _call(monkeypatch, decoded)
    assert caught.value.status_code == 401, f"expected 401 for {why}, got {caught.value.status_code}"


@pytest.mark.parametrize(("env", "expect_dev"), [("local", True), ("cloud", False)])
async def test_the_dev_user_shortcut_works_only_locally(monkeypatch: pytest.MonkeyPatch, env, expect_dev):
    """AUTH_DEV_USER signs in without a token when env is local, and is ignored in the cloud (no token: 401)."""
    store = _Store()
    settings = Settings(runtime_environment=env, gcp_project=PROJECT, auth_dev_user="dev@example.com")
    if expect_dev:
        user = await auth.human_user(authorization=None, settings=settings, store=store)  # type: ignore[arg-type]
        assert (user.user_id, user.email) == ("dev:dev@example.com", "dev@example.com"), (
            f"the local dev user must be dev:<email>, got {user}"
        )
        assert store.users.seen == [], f"the dev user must never be recorded in users, got {store.users.seen}"
    else:
        with pytest.raises(HTTPException) as caught:
            await auth.human_user(authorization=None, settings=settings, store=store)  # type: ignore[arg-type]
        assert caught.value.status_code == 401, (
            f"in the cloud AUTH_DEV_USER must not skip sign-in; expected 401, got {caught.value.status_code}"
        )


class _CertsServer:
    """A fake of Google's certificate endpoint for httpx.AsyncClient: counts fetches, answers with a set header."""

    def __init__(self, cache_control: str | None) -> None:
        self.fetches = 0
        self.cache_control = cache_control

    def handler(self, request: httpx.Request) -> httpx.Response:
        # Each answer names its fetch, so a test can tell a cached key set from a fresh one.
        self.fetches += 1
        headers = {"cache-control": self.cache_control} if self.cache_control else {}
        return httpx.Response(200, json={"k1": f"cert-{self.fetches}"}, headers=headers)


def _serve_certs(monkeypatch: pytest.MonkeyPatch, server: _CertsServer, clock: list[float]) -> None:
    """Route _firebase_certs' HTTP client to `server`, start with an empty cache, and drive monotonic from `clock`."""
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        auth.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(server.handler), **kw)
    )
    monkeypatch.setattr(auth, "_certs", {})
    monkeypatch.setattr(auth, "_certs_expire_at", 0.0)
    monkeypatch.setattr(auth.time, "monotonic", lambda: clock[0])


async def test_firebase_certs_are_cached_for_the_max_age_google_gives(monkeypatch: pytest.MonkeyPatch):
    """The keys are fetched once and reused until Cache-Control's max-age runs out, then fetched again."""
    server, clock = _CertsServer("public, max-age=100, must-revalidate"), [1000.0]
    _serve_certs(monkeypatch, server, clock)
    first = await auth._firebase_certs()  # the cache is the behaviour under test
    clock[0] = 1099.0
    second = await auth._firebase_certs()
    assert (first, second, server.fetches) == ({"k1": "cert-1"}, {"k1": "cert-1"}, 1), (
        f"within max-age the cached keys must be reused without a fetch; got {first}, {second}, {server.fetches} fetches"
    )
    clock[0] = 1101.0
    third = await auth._firebase_certs()
    assert (third, server.fetches) == ({"k1": "cert-2"}, 2), (
        f"after max-age the keys must be fetched again; got {third} after {server.fetches} fetches"
    )


async def test_firebase_certs_without_max_age_are_cached_for_five_minutes(monkeypatch: pytest.MonkeyPatch):
    """With no max-age the keys are kept 300 seconds, not refetched on every request."""
    server, clock = _CertsServer(None), [0.0]
    _serve_certs(monkeypatch, server, clock)
    await auth._firebase_certs()  # the cache is the behaviour under test
    clock[0] = 299.0
    await auth._firebase_certs()
    assert server.fetches == 1, f"expected one fetch within five minutes, got {server.fetches}"
    clock[0] = 301.0
    await auth._firebase_certs()
    assert server.fetches == 2, f"expected a second fetch after five minutes, got {server.fetches}"


@pytest.mark.parametrize(("claim", "expected"), [(True, True), (False, False), (None, False), ("true", False)])
async def test_invitation_identity_requires_verified_email(monkeypatch: pytest.MonkeyPatch, claim: object, expected: bool):
    """Email-addressed invitations can trust only Firebase's explicit boolean verification claim."""
    user = await _call(monkeypatch, _claims(email_verified=claim))
    assert user.email_verified is expected, f"expected verification {expected} for Firebase claim {claim!r}, got {user}"


async def test_team_tenant_cannot_use_root_workspace_uid(monkeypatch: pytest.MonkeyPatch):
    """A UID issued inside an unverified Team tenant has no authority over the default Firebase workspace."""
    with pytest.raises(HTTPException) as caught:
        await _call(monkeypatch, _claims(firebase={"tenant": "TeamTest", "sign_in_provider": "oidc.team"}))
    assert caught.value.status_code == 403, f"unverified Team tenant should be gated: {caught.value}"


async def test_a_service_key_cannot_use_local_human_session_shortcuts():
    """An API key presented to the private API never inherits the local developer identity."""
    with pytest.raises(HTTPException) as denied:
        await auth.human_user(authorization="Bearer psk.test", settings=Settings(auth_dev_user="developer"))
    assert denied.value.status_code == 401


async def test_unverified_password_session_cannot_access_the_api(monkeypatch: pytest.MonkeyPatch):
    """A signed Firebase password token must prove ownership before it can reach any protected route."""
    with pytest.raises(HTTPException) as caught:
        await _call(monkeypatch, _claims(firebase={"sign_in_provider": "password"}, email_verified=False))
    assert caught.value.status_code == 403, "unverified password sessions must stop before authorization"


@pytest.mark.parametrize(("disabled", "revoked", "status"), [(False, False, None), (True, False, 401), (False, True, 401)])
async def test_verified_password_sessions_use_the_original_sign_in_time(
    monkeypatch: pytest.MonkeyPatch, disabled: bool, revoked: bool, status: int | None
):
    """Renewing a token cannot revive a password session revoked since its original sign-in."""
    now = int(time.time())
    calls: list[str] = []

    async def lookup(uid: str, project: str) -> auth._FirebaseAccount:
        calls.append(uid)
        assert project == PROJECT, f"revocation lookup must stay in {PROJECT}"
        return auth._FirebaseAccount(localId=uid, disabled=disabled, validSince=now - (45 if revoked else 90))

    monkeypatch.setattr(auth, "_lookup_firebase_account", lookup)
    claims = _claims(firebase={"sign_in_provider": "password"}, email_verified=True, auth_time=now - 60, iat=now - 30)
    if status:
        with pytest.raises(HTTPException) as caught:
            await _call(monkeypatch, claims)
        assert caught.value.status_code == status, f"disabled={disabled}, revoked={revoked} should be denied"
    else:
        user = await _call(monkeypatch, claims)
        assert user.user_id == "uid-1", f"a valid session should open its Firebase UID, got {user.user_id}"
    assert calls == ["uid-1"], f"revocation should be checked for the signed UID, got {calls}"


async def test_firebase_revocation_lookup_reads_only_the_signed_uid(monkeypatch: pytest.MonkeyPatch):
    """Use the read-only Google credential and the app's project, then require the signed UID in the result."""
    url = f"https://identitytoolkit.googleapis.com/v1/projects/{PROJECT}/accounts:lookup"

    def headers(request_url: str) -> dict[str, str]:
        assert request_url == url, "application credentials are only sent to Identity Platform"
        return {"Authorization": "Bearer project-access"}

    def answer(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == url, "the account lookup is scoped to the configured Firebase project"
        assert request.headers["Authorization"] == "Bearer project-access", "use the project's read-only credential"
        assert request.content == b'{"localId":["uid-1"]}', "only the signed UID can be looked up"
        return httpx.Response(200, json={"users": [{"localId": "uid-1", "validSince": "1234567890"}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(auth, "_firebase_headers", headers)
    monkeypatch.setattr(auth.httpx, "AsyncClient", lambda **_options: client)
    account = await auth._lookup_firebase_account("uid-1", PROJECT)
    assert account and account.valid_since == 1234567890, "Firebase expresses the revocation cutoff in seconds"
