# pyright: strict
"""The sites module's response shapes."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from personascore.general.backend.api.schemas import Out
from personascore.general.backend.store.scoring_evidence import ScoringEvidence
from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.ontology.backend.ids import ScoringEvidenceId


class WebCaptureOut(Out):
    """Browser-specific facts about the web page captured for scoring."""

    url: str = Field(description="The requested web address.")
    final_url: str | None = Field(description="The address after redirects, when known.")
    viewport: Viewport = Field(description="Viewport used for the capture.")
    frames_skipped: int = Field(description="Number of scroll positions omitted by sampling.")


class ScoringEvidenceOut(Out):
    """Retained scoring evidence, with browser metadata only for web captures."""

    id: ScoringEvidenceId = Field(description="Identifier for the scoring evidence.")
    document_id: str | None = Field(description="Prepared document ID for native evidence.")
    web_capture: WebCaptureOut | None = Field(description="Browser metadata for web evidence.")
    outcome: CaptureOutcome = Field(description="How evidence preparation ended.")
    detail: str | None = Field(description="Preparation failure reason, when available.")
    page_count: int = Field(description="Number of pages in the evidence PDF.")
    pdf_sha256: str | None = Field(description="SHA-256 of the evidence PDF, when available.")
    created_at: datetime = Field(description="Evidence creation time in UTC.")


def scoring_evidence_out(capture: ScoringEvidence) -> ScoringEvidenceOut:
    """Publish references and display metadata while keeping private file paths internal."""
    web = (
        WebCaptureOut(
            url=capture.url,
            final_url=capture.final_url,
            viewport=capture.viewport,
            frames_skipped=capture.frames_skipped,
        )
        if capture.url is not None and capture.viewport is not None
        else None
    )
    return ScoringEvidenceOut(
        id=capture.id,
        document_id=capture.document_id,
        web_capture=web,
        outcome=capture.outcome,
        detail=capture.detail,
        page_count=capture.page_count,
        pdf_sha256=capture.pdf_sha256,
        created_at=capture.created_at,
    )
