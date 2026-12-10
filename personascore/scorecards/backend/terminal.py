# pyright: strict
"""Grade evidence in the caller's process with the same grader used by web runs."""

from __future__ import annotations

import hashlib
from io import BytesIO
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.llm.features import feature_issues
from personascore.general.backend.store.evaluations import CriterionResult, Score
from personascore.general.backend.store.scoped import ProjectDocument
from personascore.general.backend.store.score_runs import MAX_RUN_CARDS
from personascore.general.backend.store.scorecards import CardContent, Scorecard
from personascore.ontology.backend.enums import Viewport
from personascore.scorecards.backend.grading import GradingFailedError, grade
from personascore.sites.backend.capture import MAX_FRAMES

if TYPE_CHECKING:
    from personascore.general.backend.config import Settings
    from personascore.general.backend.llm.runtime import LlmRun

MAX_PDF_BYTES = 20 * 1024 * 1024


class CardGrade(BaseModel):
    """One card's result across all usable repeats."""

    card: CardContent = Field(description="Exact rubric supplied to the grader.")
    revision: str | None = Field(default=None, description="Stored revision ID when grading a saved card.")
    score: Score | None = Field(default=None, description="Mean score across usable repeats.")
    totals: list[Score] = Field(default_factory=list, description="Individual repeat totals, in order.")
    criteria: list[CriterionResult] = Field(default_factory=list, description="Findings in criterion order.")
    error: str | None = Field(default=None, description="Reason a card failed to produce a grade.")


class DocumentGrade(BaseModel):
    """Report for one PDF capture shared by the selected cards."""

    version: int = Field(default=1, description="Version of the report file format.")
    source: str = Field(description="Supplied filename or captured URL.")
    subject: str | None = Field(default=None, description="Stable page label for comparing multiple local captures.")
    viewport: Viewport | None = Field(default=None, description="Screen size used for browser captures.")
    digest: str = Field(description="SHA-256 of the exact PDF sent to the grader.")
    pages: int = Field(description="Number of pages available as evidence.")
    model: str = Field(description="Model used to grade the evidence.")
    effort: str = Field(description="Model effort setting.")
    repeats: int = Field(description="Requested number of repeats per card.")
    cards: list[CardGrade] = Field(description="Grades in selection order.")
    input_tokens: int = Field(description="Provider input tokens used so far.")
    output_tokens: int = Field(description="Provider output tokens used so far.")
    cost_usd: float = Field(description="Estimated provider cost in US dollars.")


class SavedGrade(ProjectDocument):
    """A completed terminal report and the managed PDF it grades."""

    report: DocumentGrade = Field(description="Scoring result with its pinned rubric and evidence.")
    original: str | None = Field(default=None, description="Native upload retained in this workspace.")
    cover: str | None = Field(default=None, description="First-page cover retained in this workspace.")
    evidence: str = Field(description="Path to the capture relative to the workspace's managed directory.")


def pdf_pages(pdf: bytes) -> int:
    """Validate a PDF and bound evidence before starting any provider call."""
    if len(pdf) > MAX_PDF_BYTES:
        raise ValueError("The PDF exceeds 20 MiB.")
    # Count actual pages rather than asking the model to interpret its own evidence bounds.
    try:
        reader = PdfReader(BytesIO(pdf), strict=True)
        if reader.is_encrypted:
            raise ValueError("Supply an unencrypted PDF.")
        pages = len(reader.pages)
    except PyPdfError as error:
        raise ValueError("Supply a readable PDF.") from error
    if not 1 <= pages <= MAX_FRAMES:
        raise ValueError(f"The PDF must have between 1 and {MAX_FRAMES} pages.")
    return pages


async def _score(llm: LlmRun, settings: Settings, card: CardContent, pdf: bytes, pages: int) -> CardGrade:
    revision = card.id if isinstance(card, Scorecard) else None
    try:
        criteria, totals = await grade(llm, settings, card, pdf=pdf, pages=pages)
    except (GradingFailedError, ModelUnavailable) as error:
        return CardGrade(card=card, revision=revision, error=str(error) or "The grading model is unavailable.")
    return CardGrade(
        card=card, revision=revision, score=round(sum(totals) / len(totals), 1), totals=totals, criteria=criteria
    )


async def grade_document(
    llm: LlmRun,
    settings: Settings,
    cards: list[CardContent],
    *,
    pdf: bytes,
    source: str,
    subject: str | None = None,
    viewport: Viewport | None = None,
) -> DocumentGrade:
    """Grade a bounded PDF once per selected card, preserving usable grades if any card fails."""
    if not 1 <= len(cards) <= MAX_RUN_CARDS:
        raise ValueError(f"Select between 1 and {MAX_RUN_CARDS} scorecards.")
    if any(card.archived for card in cards):
        raise ValueError("Select active scorecards.")
    if settings.model_grade:
        settings = settings.model_copy(update={"model_analysis": settings.model_grade})
    # Apply the same PDF capability check as web quotes before opening a provider connection.
    if issue := feature_issues(settings, grade=settings.model_analysis)["scoring"]:
        raise ValueError(f"Configure {issue} before grading a document.")
    pages = pdf_pages(pdf)
    results = [await _score(llm, settings, card, pdf, pages) for card in cards]
    return DocumentGrade(
        source=source,
        subject=subject,
        viewport=viewport,
        digest=hashlib.sha256(pdf).hexdigest(),
        pages=pages,
        model=settings.model_analysis,
        effort=settings.effort_analysis,
        repeats=settings.grade_repeats,
        cards=results,
        input_tokens=llm.input_tokens,
        output_tokens=llm.output_tokens,
        cost_usd=llm.cost_usd,
    )
