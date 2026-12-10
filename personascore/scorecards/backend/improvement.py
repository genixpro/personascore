# pyright: strict
"""Determine whether two finished scores can support an improvement decision."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime

    from personascore.general.backend.store.score_runs import ScoreRun
    from personascore.ontology.backend.enums import Viewport
    from personascore.scorecards.backend.terminal import SavedScoringReport


@dataclass(frozen=True)
class ReviewKey:
    """Conditions that need to agree before two runs are comparable."""

    page: str
    rubric: tuple[str, ...]
    viewport: Viewport | None
    model: str | None
    settings: tuple[str, ...]


def review_web_run(run: ScoreRun) -> ReviewKey:
    """Use the same comparison fields that existing web improvements expect."""
    source = run.document.filename if run.document else (run.url or "")
    if judge := run.effective_judge:
        return ReviewKey(
            run.comparison_label or source,
            tuple(run.scorecard_revision_ids),
            run.viewport,
            None,
            (run.tier, judge.model_dump_json()),
        )
    return ReviewKey(run.comparison_label or source, tuple(run.scorecard_revision_ids), run.viewport, run.model, (run.tier,))


def review_terminal_run(run: SavedScoringReport) -> ReviewKey | None:
    """Use a page label and the exact rubric and model settings from a saved terminal score."""
    report = run.report
    if len(report.evaluations) != 1 or report.evaluations[0].score is None:
        return None
    evaluation = report.evaluations[0]
    rubric = evaluation.scorecard_revision_id or evaluation.scorecard.model_dump_json()
    return ReviewKey(
        report.comparison_label or report.source,
        (rubric,),
        report.viewport,
        report.model,
        (report.effort, str(report.repeats)),
    )


def is_revision(before: ReviewKey, after: ReviewKey, *, started: datetime, revised: datetime) -> bool:
    """A reviewed change needs a later comparable score."""
    return after == before and revised > started
