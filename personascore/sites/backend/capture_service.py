"""Cloud Run IAM-protected capture entry point. Its runtime has no database, storage or model permissions."""

import hmac
import os

from fastapi import FastAPI, Header, HTTPException

from personascore.sites.backend.browser import BrowserCapturer
from personascore.sites.backend.remote import CapturePacket, CaptureRequest

app = FastAPI(openapi_url=None)


@app.post("/capture")
async def capture(body: CaptureRequest, authorization: str | None = Header(default=None)) -> CapturePacket:
    """Use the same request guard, robots policy and public-only proxy as local capture."""
    mode = os.getenv("CAPTURE_AUTH_MODE", "cloud-run")
    if mode != "cloud-run":
        secret = os.getenv("CAPTURE_SHARED_SECRET", "")
        if mode != "shared-secret" or len(secret) < 32:
            raise HTTPException(503, "Configure capture authentication.")
        if not hmac.compare_digest((authorization or "").encode(), f"Bearer {secret}".encode()):
            raise HTTPException(401, "Worker authentication required.")
    result = await BrowserCapturer(sandboxed=False).capture(body.url, body.viewport)
    return CapturePacket.model_validate(result)
