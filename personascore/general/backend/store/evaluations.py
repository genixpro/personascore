# pyright: strict
"""The stored scorecard evaluation and its repository for per-revision results.

An evaluation is one scorecard graded against one capture, several times over. The model's grades vary from one
repeat to the next by about as much as real differences between pages, so an evaluation keeps the range of every
score beside its mean, and the app shows a difference inside that range as noise.
"""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.enums import Viewport
from personascore.ontology.backend.ids import ScorecardRevisionId, ScoreRunId, ScoringEvidenceId, id_pattern
from personascore.ontology.backend.measures import Agreement, grading_agreement
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import StoredId

COLLECTION = "scorecard_evaluations"

Score = Annotated[float, Field(ge=0, le=100)]
"""A score on the 0 to 100 scale."""


class CriterionResult(BaseModel):
    """One criterion's result across an evaluation's repeats."""

    model_config = ConfigDict(extra="ignore")

    agreement: Agreement | None = Field(description="Agreement across successful gradings of this result.", default=None)
    criterion_id: str = Field(description="The criterion's id on the scorecard.")
    criterion_title: str = Field(description="The criterion title at the evaluated revision.")
    weight: float = Field(gt=0, description="The criterion's weight on the card when it was graded.")
    score: Score = Field(description="The mean of the repeats' scores.")
    low: Score = Field(description="The lowest score any repeat gave.")
    high: Score = Field(description="The highest score any repeat gave.")
    page: int = Field(ge=1, description="The one-based PDF page of the capture the judgment rests on.")
    evidence: str = Field(description="What the grader saw there, or the specific thing that is missing.")
    improvement: str = Field(description="One change to the page that would raise this score.")

    @model_validator(mode="after")
    def _mean_is_within_range(self) -> Self:
        """The mean lies between the lowest and highest repeat."""
        if not self.low <= self.score <= self.high:
            raise ValueError(f"criterion {self.criterion_id}: the score must lie between low and high")
        return self


class ScorecardEvaluation(ProjectDocument):
    """One scorecard's evaluation of one capture.

    `created_at` is when grading finished.
    """

    id: Annotated[StoredId, id_pattern("eval")] = Field(description="The evaluation's id, stored as MongoDB's `_id`.")
    run_id: ScoreRunId = Field(description="The scoring run the evaluation was made in.")
    scorecard_revision_id: ScorecardRevisionId = Field(description="The scorecard that was graded.")
    evidence_id: ScoringEvidenceId = Field(description="The capture that was graded.")
    viewport: Viewport | None = Field(default=None, description="Browser viewport for web scoring.")
    model: str = Field(description="The model that graded it. Scores compare only between evaluations by one model.")
    sample_scores: list[Score] = Field(description="Each successful repeat's weighted total, in the order they ran.")
    score: Score | None = Field(default=None, description="The mean of the repeats' totals; None if grading failed.")
    criterion_results: list[CriterionResult] = Field(
        default_factory=list[CriterionResult], description="Each criterion's result, in the card's order."
    )
    error: str | None = Field(default=None, description="Why there is no score, in plain language; None when there is one.")

    @model_validator(mode="after")
    def _scored_or_failed(self) -> Self:
        """An evaluation either has a total, its repeats and its criteria, or says why it has none."""
        if self.score is None:
            if not self.error:
                raise ValueError("an evaluation without a score must say why")
        elif not self.sample_scores or not self.criterion_results:
            raise ValueError("a scored evaluation keeps its repeats and its criteria")
        return self

    @property
    def low(self) -> float | None:
        """The lowest repeat's total, or None if grading failed."""
        return min(self.sample_scores) if self.sample_scores else None

    @property
    def high(self) -> float | None:
        """The highest repeat's total, or None if grading failed."""
        return max(self.sample_scores) if self.sample_scores else None


class ScorecardEvaluationRepository(ScopedRepository[ScorecardEvaluation]):
    """Reads and writes a project's evaluations."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, ScorecardEvaluation)

    async def ensure_indexes(self) -> None:
        """Index evaluations by the run that shares their capture."""
        await super().ensure_indexes()
        await self._coll.create_index([("workspace_id", 1), ("project_id", 1), ("run_id", 1)])

    async def agreements(self, scope: ProjectScope, ids: list[str]) -> dict[str, Agreement | None]:
        """Read just the repeat totals of the evaluations referenced by these summaries."""
        if not ids:
            return {}
        rows = self._coll.find({**scope.filter(), "_id": {"$in": ids}}, {"sample_scores": 1})
        return {row["_id"]: grading_agreement(row["sample_scores"]) async for row in rows}

    async def for_run(self, scope: ProjectScope, run_id: str) -> list[ScorecardEvaluation]:
        """The run's evaluations in creation order."""
        return await self._find(scope, {"run_id": run_id})
