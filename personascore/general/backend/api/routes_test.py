"""The routes that belong to no module: the health check and the web app's start-up config."""

from __future__ import annotations

import httpx
import pytest

from personascore.general.backend.api import app as app_module
from personascore.general.backend.config import Settings, get_settings

# The app in memory with its settings replaced; neither route touches the database or needs a signed-in user.
pytestmark = pytest.mark.component


async def _get(monkeypatch: pytest.MonkeyPatch, path: str, settings: Settings) -> httpx.Response:
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    app = app_module.create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(path)


async def test_health_answers_without_a_token(monkeypatch: pytest.MonkeyPatch):
    response = await _get(monkeypatch, "/api/health", Settings())
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_config_carries_what_the_web_app_needs_to_sign_in(monkeypatch: pytest.MonkeyPatch):
    settings = Settings(
        public_origin="https://app.example",
        runtime_environment="cloud",
        gcp_project="pscore-proj",
        firebase_api_key="key",
        firebase_auth_domain="pscore.example",
        firebase_app_id="app-1",
        events_origin="https://events.example",
    )
    response = await _get(monkeypatch, "/api/config", settings)
    assert response.status_code == 200
    assert response.json() == {
        "auth_mode": "firebase",
        "billing_mode": "prepaid",
        "features": dict.fromkeys(("scoring", "research", "artwork", "calibration"), True),
        "agent_session": False,
        "document_scoring": False,
        "firebase": {"api_key": "key", "auth_domain": "pscore.example", "project_id": "pscore-proj", "app_id": "app-1"},
        "auth_dev_user": None,
        "events_origin": "https://events.example",
    }


async def test_the_dev_user_is_announced_only_by_a_local_process(monkeypatch: pytest.MonkeyPatch):
    local = await _get(monkeypatch, "/api/config", Settings(runtime_environment="local", auth_dev_user="dev@example.com"))
    assert local.json()["auth_dev_user"] == "dev@example.com"
    # A cloud process with the variable set by mistake must not tell browsers to skip sign-in.
    cloud = await _get(
        monkeypatch,
        "/api/config",
        Settings(public_origin="https://app.example", runtime_environment="cloud", auth_dev_user="dev@example.com"),
    )
    assert cloud.json()["auth_dev_user"] is None


async def test_local_config_discloses_capability_and_billing_without_operator_secrets(monkeypatch):
    config = Settings.model_validate(
        {"deployment_preset": "local", "openai_api_key": "offline-private-key", "auth_allow_private_network": True}
    )
    response = await _get(monkeypatch, "/api/config", config)
    assert response.json()["billing_mode"] == "unmetered"
    assert response.json()["features"]["scoring"] is True
    assert "offline-private-key" not in response.text
