"""Cloud Run IAM-protected capture entry point. Its runtime has no database, storage or model permissions."""

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from pydantic import ValidationError
from pydantic_settings import SettingsError

from personascore.sites.backend.browser import BrowserCapturer
from personascore.sites.backend.capture_settings import CaptureServiceSettings
from personascore.sites.backend.remote import CapturePacket, CaptureRequest


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Validate the service's narrow configuration before accepting requests."""
    application.state.capture_settings = CaptureServiceSettings()
    yield
    del application.state.capture_settings


app = FastAPI(openapi_url=None, lifespan=lifespan)


@app.post("/capture")
async def capture(body: CaptureRequest, authorization: str | None = Header(default=None)) -> CapturePacket:
    """Use the same request guard, robots policy and public-only proxy as local capture."""
    try:
        configured = getattr(app.state, "capture_settings", None)
        settings = configured if isinstance(configured, CaptureServiceSettings) else CaptureServiceSettings()
    except (ValidationError, SettingsError):
        raise HTTPException(503, "Configure capture authentication.") from None
    if settings.capture_auth_mode == "shared-secret":
        expected = f"Bearer {settings.capture_shared_secret}".encode()
        if not hmac.compare_digest((authorization or "").encode(), expected):
            raise HTTPException(401, "Worker authentication required.")
    result = await BrowserCapturer(sandboxed=False).capture(body.url, body.viewport)
    return CapturePacket.model_validate(result)
