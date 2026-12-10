"""The isolated capture service must return identical page evidence across its process boundary."""

import pytest

from personascore.ontology.backend.enums import CaptureOutcome
from personascore.sites.backend.capture import Captured
from personascore.sites.backend.remote import CapturePacket

pytestmark = [pytest.mark.unit]


def test_arbitrary_pdf_bytes_survive_transport():
    page = Captured(outcome=CaptureOutcome.ok, pdf=b"%PDF-\xff", text="Café", frames=1)
    packed = CapturePacket.model_validate(page)
    assert CapturePacket.model_validate_json(packed.model_dump_json()).captured() == page


def test_cover_survives_capture_transport():
    page = Captured(outcome=CaptureOutcome.ok, pdf=b"%PDF", frames=1, cover=b"RIFF\xffWEBP")
    assert CapturePacket.model_validate_json(CapturePacket.model_validate(page).model_dump_json()).captured() == page


async def test_private_capture_requires_the_worker_secret(monkeypatch):
    from unittest.mock import AsyncMock

    import httpx

    from personascore.sites.backend.browser import BrowserCapturer
    from personascore.sites.backend.capture_service import app

    browser = AsyncMock(return_value=Captured(outcome=CaptureOutcome.ok, pdf=b"%PDF-fixture"))
    monkeypatch.setattr(BrowserCapturer, "capture", browser)
    monkeypatch.setenv("CAPTURE_AUTH_MODE", "shared-secret")
    monkeypatch.setenv("CAPTURE_SHARED_SECRET", "private-test-secret-for-capture-only")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://capture") as client:
        response = await client.post("/capture", json={"url": "https://example.org", "viewport": "desktop"})
    assert response.status_code == 401
    browser.assert_not_awaited()


def test_capture_configuration_is_checked_offline(monkeypatch, capsys):
    from personascore.general.backend.config_cli import main

    monkeypatch.setenv("CAPTURE_AUTH_MODE", "shared-secret")
    monkeypatch.setenv("CAPTURE_SHARED_SECRET", "short")
    assert main(["validate", "--role", "capture"]) == 1
    assert "CAPTURE_SHARED_SECRET" in capsys.readouterr().err
