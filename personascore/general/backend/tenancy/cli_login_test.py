"""The web and terminal share an identity while account sessions remain separately revocable."""

import base64
import hashlib

import httpx
import pytest

from personascore.general.backend.api import app as app_module
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.tenancy.auth import get_store

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_browser_approval_returns_only_a_code_and_terminal_can_disconnect(
    store: Store, monkeypatch: pytest.MonkeyPatch
):
    settings = Settings(runtime_environment="local", auth_dev_user="cli@example.test")
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    app = app_module.create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    verifier = "x" * 43
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=settings.resolved_public_origin) as client:
        approved = await client.post(
            "/api/cli/approve", headers={"Origin": settings.resolved_public_origin}, json={"challenge": challenge}
        )
        assert approved.status_code == 201
        code = approved.json()["code"]
        pair = (await client.post("/api/cli/exchange", json={"code": code, "verifier": verifier})).json()
        headers = {"Authorization": f"Bearer {pair['access_token']}"}
        assert (await client.get("/api/me", headers=headers)).json()["user_id"] == "dev:cli@example.test"
        inventory = (await client.get("/api/cli/sessions", headers=headers)).json()
        assert len(inventory) == 1
        assert (await client.delete("/api/cli/sessions/" + inventory[0]["id"], headers=headers)).status_code == 204
        assert (await client.get("/api/me", headers=headers)).status_code == 401


async def test_terminal_permissions_follow_current_membership_and_account_revocation(
    store: Store, workspace, monkeypatch: pytest.MonkeyPatch
):
    from personascore.conftest import WORKSPACE_ID
    from personascore.general.backend.tenancy import auth
    from personascore.ontology.backend.enums import MemberRole

    settings = Settings(
        runtime_environment="cloud",
        gcp_project="test",
        public_origin="https://example.test",
        checkout_return_origin="https://example.test",
    )
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    app = app_module.create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    verifier = "y" * 43
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    code = await store.cli_sessions.approve(
        user_id="member", challenge=challenge, origin=settings.resolved_public_origin, auth_time=100
    )
    pair = await store.cli_sessions.exchange(code, verifier, settings.resolved_public_origin)
    assert pair
    account = {"localId": "member", "email": "member@example.test", "validSince": 99}

    async def lookup(uid, project):
        return auth._FirebaseAccount.model_validate(account)

    monkeypatch.setattr(auth, "_lookup_firebase_account", lookup)
    headers = {"Authorization": f"Bearer {pair.access_token}"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=settings.resolved_public_origin, headers=headers
    ) as client:
        path = f"/api/workspaces/{WORKSPACE_ID}/projects"
        assert (await client.get(path)).status_code == 404
        await store.memberships.add(WORKSPACE_ID, "member", MemberRole.member)
        assert (await client.get(path)).status_code == 200
        assert (await client.get(f"/api/workspaces/{WORKSPACE_ID}/api-keys")).status_code == 403
        assert (
            await client.post(
                "/api/cli/approve", headers={"Origin": settings.resolved_public_origin}, json={"challenge": challenge}
            )
        ).status_code == 403
        account["validSince"] = 101
        assert (await client.get(path)).status_code == 401


async def test_disconnect_with_refresh_secret_consumes_whole_session(store: Store, monkeypatch: pytest.MonkeyPatch):
    from personascore.general.backend.api.client_testing import api_client

    settings = Settings(runtime_environment="local", auth_dev_user="terminal@example.test")
    verifier = "z" * 43
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    code = await store.cli_sessions.approve(
        user_id="member", challenge=challenge, origin=settings.resolved_public_origin, auth_time=100
    )
    pair = await store.cli_sessions.exchange(code, verifier, settings.resolved_public_origin)
    assert pair is not None
    async with api_client(store, monkeypatch, settings=settings) as client:
        for _ in range(2):
            ended = await client.post("/api/cli/disconnect", json={"refresh_token": pair.refresh_token})
            assert ended.status_code == 204
    assert await store.cli_sessions.identity(pair.access_token, settings.resolved_public_origin) is None


async def test_local_browser_approval_and_password_reset_apply_to_the_terminal(store, monkeypatch):
    from personascore.general.backend.tenancy.installation_auth import set_password

    settings = Settings(auth_mode="password")
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    app = app_module.create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    email = "operator@example.test"
    await set_password(store, email, "offline passphrase", reset=False)
    verifier = "v" * 43
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=settings.resolved_public_origin) as client:
        assert (
            await client.post("/api/auth/login", json={"email": email, "password": "offline passphrase"})
        ).status_code == 204
        approval = await client.post(
            "/api/cli/approve", headers={"Origin": settings.resolved_public_origin}, json={"challenge": challenge}
        )
        assert approval.status_code == 201
        pair = (await client.post("/api/cli/exchange", json={"code": approval.json()["code"], "verifier": verifier})).json()
        client.cookies.clear()
        headers = {"Authorization": f"Bearer {pair['access_token']}"}
        assert (await client.get("/api/me", headers=headers)).json()["email"] == email
        await set_password(store, email, "new offline passphrase", reset=True)
        assert (await client.get("/api/me", headers=headers)).status_code == 401
