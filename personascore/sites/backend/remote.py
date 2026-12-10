"""Cloud capture transport. Only the worker authenticates; the browser runs in a separate unprivileged service."""

import asyncio
from dataclasses import fields

import httpx
from google.auth.transport.requests import Request
from google.oauth2.id_token import fetch_id_token
from pydantic import BaseModel, ConfigDict, Field

from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.sites.backend.capture import Captured


class CaptureRequest(BaseModel):
    """A single guarded page capture, requested by a worker authenticated by Cloud Run IAM."""

    url: str = Field(max_length=2000, description="Public web page to capture.")
    viewport: Viewport = Field(description="Capture viewport.")


class CapturePacket(BaseModel):
    """Transport the complete browser result, encoding PDF bytes only on the wire."""

    model_config = ConfigDict(from_attributes=True, ser_json_bytes="base64", val_json_bytes="base64")
    outcome: CaptureOutcome = Field(description="Capture outcome.")
    detail: str | None = Field(description="Reason for refusal or failure.")
    final_url: str | None = Field(description="Resolved public URL.")
    pdf: bytes | None = Field(description="Captured pages as a PDF.")
    cover: bytes | None = Field(default=None, description="First captured frame as a WebP thumbnail.")
    text: str = Field(description="Visible page text.")
    frames: int = Field(ge=0, description="Captured frames.")
    frames_skipped: int = Field(ge=0, description="Skipped frames.")
    page_height: int | None = Field(description="Height of the captured page.")

    def captured(self) -> Captured:
        """Reconstitute the worker's ordinary capture result."""
        return Captured(**{field.name: getattr(self, field.name) for field in fields(Captured)})


async def identity_token(origin: str) -> str:
    """Obtain a short-lived worker identity token bound to one private Cloud Run service."""
    token = await asyncio.to_thread(fetch_id_token, Request(), origin)
    if not isinstance(token, str) or not token:
        raise RuntimeError("Worker identity is unavailable.")
    return token


class RemoteCapturer:
    """Call the configured Cloud Run service with a short-lived, audience-bound worker identity token."""

    def __init__(self, origin: str, *, shared_secret: str | None = None) -> None:
        if shared_secret is not None and len(shared_secret) < 32:
            raise ValueError("CAPTURE_SHARED_SECRET needs at least 32 characters.")
        self.shared_secret = shared_secret
        self.origin = origin

    async def capture(self, url: str, viewport: Viewport) -> Captured:
        """Send the target as data, keeping credentials bound to the configured service origin."""
        token = self.shared_secret or await identity_token(self.origin)
        async with httpx.AsyncClient(timeout=180, follow_redirects=False) as client:
            response = await client.post(
                self.origin + "/capture",
                headers={"Authorization": f"Bearer {token}"},
                json=CaptureRequest(url=url, viewport=viewport).model_dump(mode="json"),
            )
            response.raise_for_status()
            return CapturePacket.model_validate_json(response.content).captured()
