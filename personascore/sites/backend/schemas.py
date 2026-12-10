# pyright: strict
"""The sites module's response shapes."""

from __future__ import annotations

from datetime import datetime

from pydantic import ConfigDict, Field

from personascore.general.backend.api.schemas import Out, optional_response_fields
from personascore.general.backend.store.captures import Capture
from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.ontology.backend.ids import CaptureId


class CaptureOut(Out):
    """One attempt to capture a page: what was asked for and how it ended. The PDF is fetched separately."""

    model_config = ConfigDict(json_schema_extra=optional_response_fields)

    native: bool = Field(
        default=False,
        description="Whether the evidence is a native document.",
        json_schema_extra={"x-response-optional": True},
    )
    id: CaptureId = Field(description="The capture's id.")
    url: str = Field(description="The address that was asked for.")
    final_url: str | None = Field(default=None, description="The address that answered, after redirects.")
    viewport: Viewport = Field(description="The screen size it was taken at.")
    outcome: CaptureOutcome = Field(description="How the attempt ended. Only `ok` has a PDF.")
    detail: str | None = Field(default=None, description="For a capture that is not `ok`: what happened.")
    frames: int = Field(description="How many screenshots the PDF holds, one per PDF page.")
    frames_skipped: int = Field(description="How many scroll positions were left out of a page longer than the cap.")
    created_at: datetime = Field(description="When it was taken (UTC).")


def capture_out(capture: Capture) -> CaptureOut:
    """A stored capture as the API sends it. Where its files are kept is not part of the answer."""
    return CaptureOut(
        id=capture.id,
        native=capture.original_path is not None,
        url=capture.url,
        final_url=capture.final_url,
        viewport=capture.viewport,
        outcome=capture.outcome,
        detail=capture.detail,
        frames=capture.frames,
        frames_skipped=capture.frames_skipped,
        created_at=capture.created_at,
    )
