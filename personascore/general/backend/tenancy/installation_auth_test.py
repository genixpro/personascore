"""Browser sign-in for an operator-managed installation."""

import httpx
import pytest

from personascore.general.backend.api import app as app_module
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.tenancy.auth import get_store

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_password_reset_revokes_existing_browser_access(store, monkeypatch):
    settings = Settings.model_validate({"auth_mode": "password", "auth_dev_user": "old-dev"})
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    app = app_module.create_app()
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_settings] = lambda: settings
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://team.test") as client:
        assert (await client.get("/api/me")).status_code == 401
        from personascore.general.backend.tenancy.installation_auth import set_password

        await set_password(store, "user@example.com", "first example passphrase", reset=False)
        login = await client.post(
            "/api/auth/login", json={"email": "user@example.com", "password": "first example passphrase"}
        )
        assert login.status_code == 204
        assert "HttpOnly" in login.headers["set-cookie"]
        me = await client.get("/api/me")
        assert me.status_code == 200
        uid = me.json()["user_id"]
        await set_password(store, "user@example.com", "second example passphrase", reset=True)
        assert (await client.get("/api/me")).status_code == 401
        assert (
            await client.post("/api/auth/login", json={"email": "user@example.com", "password": "first example passphrase"})
        ).status_code == 401
        assert (
            await client.post("/api/auth/login", json={"email": "user@example.com", "password": "second example passphrase"})
        ).status_code == 204
        assert (await client.get("/api/me")).json()["user_id"] == uid
        assert (await client.post("/api/auth/logout", headers={"Origin": "https://other.test"})).status_code == 403
        assert (await client.post("/api/auth/logout")).status_code == 204
        assert (await client.get("/api/me")).status_code == 401


async def test_oidc_redirect_uses_registered_origin_nonce_and_pkce(monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    from authlib.integrations.starlette_client.apps import StarletteOAuth2App

    async def metadata(self):
        return {"issuer": "https://id.example", "authorization_endpoint": "https://id.example/login"}

    monkeypatch.setattr(StarletteOAuth2App, "load_server_metadata", metadata)
    settings = Settings.model_validate(
        {
            "auth_mode": "oidc",
            "public_origin": "https://team.test",
            "oidc_issuer": "https://id.example",
            "oidc_client_id": "app",
            "oidc_session_key": "a" * 40,
        }
    )
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    app = app_module.create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://team.test") as client:
        response = await client.get("/api/auth/oidc/start")
        assert response.status_code == 302
        params = parse_qs(urlsplit(response.headers["location"]).query)
        assert params["redirect_uri"] == ["https://team.test/api/auth/oidc/callback"]
        assert params["code_challenge_method"] == ["S256"]
        assert params["state"] and params["nonce"] and params["code_challenge"]
        assert (await client.get("/api/auth/oidc/callback?state=wrong&code=fake")).status_code == 401


async def test_oidc_callback_keeps_equal_email_addresses_distinct(store, monkeypatch):
    settings = Settings(
        auth_mode="oidc",
        oidc_issuer="https://id.example",
        oidc_client_id="team",
        oidc_session_key="a" * 40,
        public_origin="https://team.test",
    )
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    app = app_module.create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    from unittest.mock import AsyncMock

    verified = {"iss": settings.oidc_issuer, "email": "same@example.com", "email_verified": True}
    app.state.oidc_client.authorize_access_token = AsyncMock(
        side_effect=[
            {"userinfo": {**verified, "sub": "first"}},
            {"userinfo": {**verified, "sub": "second"}},
            {"userinfo": {**verified, "iss": "https://other.test", "sub": "second"}},
        ]
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://team.test") as client:
        assert (await client.get("/api/auth/oidc/callback")).status_code == 303
        first = (await client.get("/api/me")).json()["user_id"]
        assert (await client.get("/api/auth/oidc/callback")).status_code == 303
        assert (await client.get("/api/me")).json()["user_id"] != first
        assert (await client.get("/api/auth/oidc/callback")).status_code == 401


async def test_disabled_auth_refuses_untrusted_hosts_without_private_opt_in(monkeypatch):
    from personascore.general.backend.api.routes_test import _get

    assert (await _get(monkeypatch, "/api/config", Settings(auth_mode="shared_identity"))).status_code == 403
    trusted = Settings(auth_mode="shared_identity", auth_allow_private_network=True)
    assert (await _get(monkeypatch, "/api/config", trusted)).json()["auth_dev_user"] == "dev@example.com"


async def test_local_password_attempts_are_limited_before_verification(store):
    accounts = store.human_accounts
    for _ in range(20):
        assert await accounts.allow_login("test-peer")
    assert not await accounts.allow_login("test-peer")
    assert await accounts.allow_login("another-peer")
