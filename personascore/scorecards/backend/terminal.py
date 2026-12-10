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
from personascore.general.backend.store.scorecards import CardContent, ScorecardRevision
from personascore.ontology.backend.enums import Viewport
from personascore.ontology.backend.ids import ScorecardRevisionId
from personascore.scorecards.backend.grading import GradingFailedError, grade
from personascore.sites.backend.capture import MAX_FRAMES

if TYPE_CHECKING:
    from personascore.general.backend.config import Settings
    from personascore.general.backend.llm.runtime import LlmRun

MAX_PDF_BYTES = 20 * 1024 * 1024


class ReportEvaluation(BaseModel):
    """One scorecard's evaluation across all usable repeats."""

    scorecard: CardContent = Field(description="Exact rubric supplied to the grader.")
    scorecard_revision_id: ScorecardRevisionId | None = Field(
        default=None, description="Revision ID when grading a saved scorecard."
    )
    score: Score | None = Field(default=None, description="Mean score across usable repeats.")
    sample_scores: list[Score] = Field(default_factory=list, description="Individual repeat totals, in order.")
    criterion_results: list[CriterionResult] = Field(default_factory=list, description="Findings in criterion order.")
    error: str | None = Field(default=None, description="Reason a scorecard failed to produce a grade.")


class ScoringReport(BaseModel):
    """Report for the selected scorecards' evaluations of one PDF."""

    version: int = Field(default=1, description="Version of the report file format.")
    source: str = Field(description="Supplied filename or captured URL.")
    comparison_label: str | None = Field(
        default=None, description="Stable page label for comparing multiple local captures."
    )
    viewport: Viewport | None = Field(default=None, description="Screen size used for browser captures.")
    digest: str = Field(description="SHA-256 of the exact PDF sent to the grader.")
    pages: int = Field(description="Number of pages available as evidence.")
    model: str = Field(description="Model used to grade the evidence.")
    effort: str = Field(description="Model effort setting.")
    repeats: int = Field(description="Requested number of repeats per card.")
    evaluations: list[ReportEvaluation] = Field(description="Evaluations in scorecard selection order.")
    input_tokens: int = Field(description="Provider input tokens used so far.")
    output_tokens: int = Field(description="Provider output tokens used so far.")
    cost_usd: float = Field(description="Estimated provider cost in US dollars.")


class SavedScoringReport(ProjectDocument):
    """A completed terminal report and the managed PDF it grades."""

    report: ScoringReport = Field(description="Scoring result with its pinned rubric and evidence.")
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


async def _score(llm: LlmRun, settings: Settings, scorecard: CardContent, pdf: bytes, pages: int) -> ReportEvaluation:
    scorecard_revision_id = scorecard.id if isinstance(scorecard, ScorecardRevision) else None
    try:
        criterion_results, sample_scores = await grade(llm, settings, scorecard, pdf=pdf, pages=pages)
    except (GradingFailedError, ModelUnavailable) as error:
        return ReportEvaluation(
            scorecard=scorecard,
            scorecard_revision_id=scorecard_revision_id,
            error=str(error) or "The grading model is unavailable.",
        )
    return ReportEvaluation(
        scorecard=scorecard,
        scorecard_revision_id=scorecard_revision_id,
        score=round(sum(sample_scores) / len(sample_scores), 1),
        sample_scores=sample_scores,
        criterion_results=criterion_results,
    )


async def grade_document(
    llm: LlmRun,
    settings: Settings,
    cards: list[CardContent],
    *,
    pdf: bytes,
    source: str,
    comparison_label: str | None = None,
    viewport: Viewport | None = None,
) -> ScoringReport:
    """Grade a bounded PDF once per selected card, preserving usable grades if any card fails."""
    if not 1 <= len(cards) <= MAX_RUN_CARDS:
        raise ValueError(f"Select between 1 and {MAX_RUN_CARDS} scorecards.")
    if any(card.archived for card in cards):
        raise ValueError("Select active scorecards.")
    if settings.standard_judge_model:
        settings = settings.model_copy(update={"model_analysis": settings.standard_judge_model})
    # Apply the same PDF capability check as web quotes before opening a provider connection.
    if issue := feature_issues(settings, grade=settings.model_analysis)["scoring"]:
        raise ValueError(f"Configure {issue} before grading a document.")
    pages = pdf_pages(pdf)
    results = [await _score(llm, settings, card, pdf, pages) for card in cards]
    return ScoringReport(
        source=source,
        comparison_label=comparison_label,
        viewport=viewport,
        digest=hashlib.sha256(pdf).hexdigest(),
        pages=pages,
        model=settings.model_analysis,
        effort=settings.effort_analysis,
        repeats=settings.grade_repeats,
        evaluations=results,
        input_tokens=llm.input_tokens,
        output_tokens=llm.output_tokens,
        cost_usd=llm.cost_usd,
    )
