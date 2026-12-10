"""Cloud Run IAM-protected capture entry point. Its runtime has no database, storage or model permissions."""

from fastapi import FastAPI

from personascore.sites.backend.browser import BrowserCapturer
from personascore.sites.backend.remote import CapturePacket, CaptureRequest

app = FastAPI(openapi_url=None)


@app.post("/capture")
async def capture(body: CaptureRequest) -> CapturePacket:
    """Use the same request guard, robots policy and public-only proxy as local capture."""
    result = await BrowserCapturer(sandboxed=False).capture(body.url, body.viewport)
    return CapturePacket.model_validate(result)
