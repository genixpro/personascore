# pyright: strict
"""Installation settings owned by events."""

from typing import Literal

from pydantic import BaseModel, Field


class EventSettings(BaseModel):
    """Settings declared in the `[events]` section."""

    events_mode: Literal["auto", "poll"] = Field(
        default="auto",
        description="How the live event stream learns of changes: `auto` follows a MongoDB change stream where "
        "the server supports one and polls otherwise; `poll` always polls.",
    )
    events_stream_seconds: float = Field(
        default=50,
        description="Seconds an event stream stays open before it ends and the browser reconnects. Kept under "
        "Firebase Hosting's 60-second request limit.",
    )
    events_origin: str | None = Field(
        default=None,
        description="Origin the browser opens the event stream on, e.g. the Cloud Run address, because Firebase "
        "Hosting buffers streamed responses. None uses the page's own origin.",
    )
