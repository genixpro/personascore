# pyright: strict
"""Optimizations and their candidates: `store.content_optimizations` and `store.candidates`.

An optimization is one request to find the best content of a format for some scorecards (personascore/optimizer,
docs/design/content-optimization.md). It keeps everything that was fixed when it started, so its result means the
same thing after any later edit: its own copy of the format, the scorecard revisions it is judged with, and how
much work was asked for. Its progress lives on its job (jobs.py).

A candidate is one piece of content in an optimization: the founder's own version, or one the generator wrote. It
holds every grading it was given. A candidate is graded in checks: once when it is written, and again in the final
check if it is among the best. `check_scores` holds the candidate's score in each check, and `score`, `low` and
`high` are their mean and spread, so a score that rests on two checks carries a range.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints

from personascore.general.backend.config import ModelEffort
from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.evaluations import Score
from personascore.general.backend.store.formats import ContentFormatDefinition
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.enums import CandidateOrigin, OptimizationSize
from personascore.ontology.backend.ids import CandidateId, ContentOptimizationId, JobId, ScorecardRevisionId, id_pattern
from personascore.ontology.backend.measures import Agreement, grading_agreement
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import StoredId

MAX_SCORECARDS = 3
"""The most scorecards one optimization is judged with: each one multiplies the gradings, and so the price."""
NAME_MAX = 120
GOAL_MAX = 2000


class PinnedScorecardRevision(BaseModel):
    """One scorecard revision an optimization is judged with, fixed when it started."""

    model_config = ConfigDict(extra="ignore")

    scorecard_revision_id: ScorecardRevisionId = Field(description="The scorecard revision every candidate is graded with.")
    name: str = Field(description="The scorecard's name when the optimization started.")


class OptimizationCriterionResult(BaseModel):
    """The answer to one of a scorecard's questions about one candidate, in one grading."""

    model_config = ConfigDict(extra="ignore")

    criterion_id: str = Field(description="The question's id on the scorecard.")
    criterion_title: str = Field(description="The question, copied so the note reads on its own.")
    score: int = Field(ge=0, le=100, description="The score given for it, 0 to 100.")
    evidence: str = Field(description="What in the content the score rests on, or what was missing.")
    improvement: str = Field(description="One change to the content that would raise this score.")


class CandidateEvaluation(BaseModel):
    """One grading of one candidate with one scorecard, in one check."""

    model_config = ConfigDict(extra="ignore")

    scorecard_revision_id: ScorecardRevisionId = Field(description="The scorecard graded with.")
    check: int = Field(ge=1, description="Which check of the candidate this was: 1 when written, 2 in the final check.")
    score: Score = Field(description="The questions' scores averaged by their weights. Code computes it.")
    criterion_results: list[OptimizationCriterionResult] = Field(description="The answer to each question.")


class ContentOptimizationPlan(ProjectDocument):
    """Pinned inputs and standings for an optimization on either execution surface."""

    id: Annotated[StoredId, id_pattern("opt")] = Field(description="The optimization's id, stored as MongoDB's `_id`.")
    request_id: str = Field(description="The wizard's id for the request, so a repeated start finds this one.")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX)] = Field(
        description='What the founder calls it: "Home page hero".'
    )
    goal: Annotated[str, StringConstraints(strip_whitespace=True, max_length=GOAL_MAX)] = Field(
        default="", description="What the content should achieve, in the founder's words. Given to the model as data."
    )
    format: ContentFormatDefinition = Field(description="The format every candidate fits: this optimization's own copy.")
    cards: list[PinnedScorecardRevision] = Field(
        min_length=1, max_length=MAX_SCORECARDS, description="The scorecard revisions it is judged with."
    )
    size: OptimizationSize = Field(description="How much work was asked for.")
    rounds: int = Field(ge=1, description="How many rounds of new candidates are written.")
    per_round: int = Field(ge=1, description="How many new candidates each round asks for.")
    finalists: int = Field(ge=1, description="How many of the best are graded again in the final check.")
    model: str = Field(description="The model that writes and judges, fixed at the start.")
    effort: ModelEffort = Field(description="The effort it judges with.")
    rounds_done: int = Field(default=0, ge=0, description="How many rounds have been written and judged so far.")
    final_check_completed: bool = Field(
        default=False, description="Whether the final check has run, so the best is confirmed."
    )
    baseline_candidate_id: CandidateId | None = Field(
        default=None, description="The founder's own version, if they gave one."
    )
    best_candidate_id: CandidateId | None = Field(
        default=None, description="The best candidate so far; final once the last check completes."
    )
    best_score: Score | None = Field(
        default=None, description="That candidate's score, copied here so a list of optimizations needs no candidates."
    )
    created_by: str = Field(description="The ID of the user who asked for it.")

    @property
    def gradings_each(self) -> int:
        """How many gradings one check of one candidate takes: one with each scorecard."""
        return len(self.cards)


class ContentOptimization(ContentOptimizationPlan):
    """An optimization associated with a durable web job."""

    job_id: JobId = Field(description="The job that carries its progress and cost.")


class Candidate(ProjectDocument):
    """One piece of content in an optimization, with every grading it was given."""

    id: Annotated[StoredId, id_pattern("cand")] = Field(description="The candidate's id, stored as MongoDB's `_id`.")
    optimization_id: ContentOptimizationId = Field(description="The optimization it belongs to.")
    round: int = Field(ge=0, description="The round it was written in, from 1; 0 for the founder's own version.")
    origin: CandidateOrigin = Field(description="Where it came from.")
    parent_ids: list[CandidateId] = Field(
        default_factory=list[CandidateId], description="The earlier candidates the generator was shown when writing it."
    )
    idea: str = Field(default="", description="In a few words, what this candidate tries. Written by the generator.")
    content: dict[str, JsonValue] = Field(description="The content, by field key; it fits the optimization's format.")
    gradings: list[CandidateEvaluation] = Field(
        default_factory=list[CandidateEvaluation], description="Every grading it was given."
    )
    check_scores: list[Score] = Field(
        default_factory=list[Score], description="Its score in each check that produced one, in order."
    )
    score: Score | None = Field(default=None, description="The mean of its checks' scores; None until one is scored.")
    low: Score | None = Field(default=None, description="Its lowest check's score.")
    high: Score | None = Field(default=None, description="Its highest check's score.")


class CandidatePatch(BaseModel):
    """A candidate's updated gradings and computed totals."""

    gradings: list[CandidateEvaluation] = Field(description="All usable gradings.")
    check_scores: list[Score] = Field(description="Totals of each complete check.")
    score: Score | None = Field(description="Mean of the checks.")
    low: Score | None = Field(description="Lowest check.")
    high: Score | None = Field(description="Highest check.")


class Standing(BaseModel):
    """The leading candidate and progress at the end of a round or the final check."""

    best_candidate_id: CandidateId | None = Field(description="Identity of the leading candidate, if any.")
    best_score: Score | None = Field(description="Current score of the leading candidate.")
    final_check_completed: bool = Field(default=False, description="Whether a finalist earned a second grading.")
    rounds_done: int = Field(ge=0, description="Number of completed writing and judging rounds.")


class ContentOptimizationState(ABC):
    """The per-run persistence interface for the optimizer."""

    @abstractmethod
    async def candidates(self) -> list[Candidate]:
        """Return the run's candidates in creation order."""

    @abstractmethod
    async def append(self, candidate: Candidate) -> None:
        """Store one new candidate."""

    @abstractmethod
    async def evaluated(self, candidate: Candidate) -> None:
        """Save a candidate's completed grading and computed score."""

    @abstractmethod
    async def standing(self, standing: Standing) -> None:
        """Save the latest round's standing or the final result."""


class ContentOptimizationRepository(ScopedRepository[ContentOptimization]):
    """Reads and writes a project's optimizations."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, "content_optimizations", ContentOptimization)

    async def for_request(self, scope: ProjectScope, request_id: str) -> ContentOptimization | None:
        """The optimization a wizard's request already started, if any, so a repeated start makes no second one."""
        found = await self._find(scope, {"request_id": request_id})
        return found[0] if found else None

    async def count_since(self, scope: WorkspaceScope, since: datetime) -> int:
        """How many optimizations the whole workspace has started since `since`, for the daily cap.

        The one read here that spans projects: the cap is the workspace's, and the count reveals nothing of
        any project's contents.
        """
        return await self._coll.count_documents({**scope.filter(), "created_at": {"$gte": since}})


class CandidateRepository(ScopedRepository[Candidate]):
    """Reads and writes the candidates of a project's optimizations."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, "optimization_candidates", Candidate)

    async def ensure_indexes(self) -> None:
        """One optimization's candidates are always read together."""
        await super().ensure_indexes()
        await self._coll.create_index([("workspace_id", 1), ("project_id", 1), ("optimization_id", 1)])

    async def agreements(self, scope: ProjectScope, ids: list[str]) -> dict[str, Agreement | None]:
        """Read only the winning candidates' checks for the list."""
        if not ids:
            return {}
        rows = self._coll.find({**scope.filter(), "_id": {"$in": ids}}, {"check_scores": 1})
        return {row["_id"]: grading_agreement(row["check_scores"]) async for row in rows}

    async def for_optimization(self, scope: ProjectScope, optimization_id: str) -> list[Candidate]:
        """An optimization's candidates in the order they were written."""
        return await self._find(scope, {"optimization_id": optimization_id})

    async def gradings_delivered(self, scope: ProjectScope, optimization_id: str) -> int:
        """How many gradings an optimization's candidates hold in all: what the workspace is charged for."""
        rows = await self._coll.aggregate(
            [
                {"$match": {"optimization_id": optimization_id, **scope.filter()}},
                {"$group": {"_id": None, "n": {"$sum": {"$size": "$gradings"}}}},
            ]
        )
        return next(iter([int(row["n"]) async for row in rows]), 0)


class RepositoryOptimizationState(ContentOptimizationState):
    """Keep every answered grading durable for the hosted job and its wallet settlement."""

    def __init__(
        self, plan: ContentOptimization, optimizations: ContentOptimizationRepository, candidates: CandidateRepository
    ) -> None:
        self._plan = plan
        self._optimizations = optimizations
        self._candidates = candidates

    async def candidates(self) -> list[Candidate]:
        """Read the persisted candidate set for this optimization."""
        return await self._candidates.for_optimization(self._plan.scope, self._plan.id)

    async def append(self, candidate: Candidate) -> None:
        """Persist a candidate belonging to this optimization."""
        if candidate.optimization_id != self._plan.id:
            raise ValueError("Candidate belongs to another optimization.")
        await self._candidates.insert(self._plan.scope, candidate)

    async def evaluated(self, candidate: Candidate) -> None:
        """Persist only the scoring fields of a validated candidate."""
        if candidate.optimization_id != self._plan.id or candidate.scope != self._plan.scope:
            raise ValueError("Candidate belongs to another optimization.")
        checked = Candidate.model_validate(candidate.model_dump())
        fields = checked.model_dump(include={"gradings", "check_scores", "score", "low", "high"})
        await self._candidates.update(self._plan.scope, checked.id, CandidatePatch.model_validate(fields))

    async def standing(self, standing: Standing) -> None:
        """Persist the leader without rewriting pinned model settings."""
        await self._optimizations.update(self._plan.scope, self._plan.id, standing)
