# pyright: strict
"""Improvements and their written versions: `store.improvements` and `store.improvement_versions` (docs/design/improve.md).

An improvement is one piece of work to make a page or a piece of content better, judged against a starting version.
Its `mode` says who makes the new versions:

- **You revise** (`human`): the team changes the page and scores it again. `starting_version_id` is a completed score run
  with one scorecard; the versions are the later comparable runs of the same page, found when read rather than
  copied here (personascore/improvements/backend/routes.py).
- **AI writes** (`ai`): the improvement's job writes versions to a content format, judges them with up to three
  scorecards and refines the best over rounds. Everything fixed when it started is in `ai`, so its result means the
  same thing after any later edit. Its versions are `Version` records.

Either kind ends when the team records a `decision` naming the version they chose.

A version is graded in checks: once when it is written, and again in the final check if it is among the best.
`check_scores` holds the version's score in each check, and `score`, `low` and `high` are their mean and spread, so
a score that rests on two checks carries a range.

"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

from personascore.general.backend.config import ModelEffort
from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.evaluations import Score
from personascore.general.backend.store.formats import ContentFormatDefinition
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.enums import ImprovementMode, ImprovementSize, VersionOrigin
from personascore.ontology.backend.ids import ImprovementId, JobId, ScorecardRevisionId, VersionId, id_pattern
from personascore.ontology.backend.measures import Agreement, grading_agreement
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import StoredId

MAX_SCORECARDS = 3
"""The most scorecards one improvement is judged with: each one multiplies the gradings, and so an AI one's price."""
NAME_MAX = 120
GOAL_MAX = 2000
NOTE_MAX = 2000


class PinnedScorecardRevision(BaseModel):
    """One scorecard revision an improvement is judged with, fixed when it started."""

    model_config = ConfigDict(extra="ignore")

    scorecard_revision_id: ScorecardRevisionId = Field(description="The scorecard revision every version is graded with.")
    name: str = Field(description="The scorecard's name when the improvement started.")


class VersionCriterionResult(BaseModel):
    """The answer to one of a scorecard's questions about one version, in one grading."""

    model_config = ConfigDict(extra="ignore")

    criterion_id: str = Field(description="The question's id on the scorecard.")
    criterion_title: str = Field(description="The question, copied so the note reads on its own.")
    score: int = Field(ge=0, le=100, description="The score given for it, 0 to 100.")
    evidence: str = Field(description="What in the content the score rests on, or what was missing.")
    improvement: str = Field(description="One change to the content that would raise this score.")


class VersionEvaluation(BaseModel):
    """One grading of one version with one scorecard, in one check."""

    model_config = ConfigDict(extra="ignore")

    scorecard_revision_id: ScorecardRevisionId = Field(description="The scorecard graded with.")
    check: int = Field(ge=1, description="Which check of the version this was: 1 when written, 2 in the final check.")
    score: Score = Field(description="The questions' scores averaged by their weights. Code computes it.")
    criterion_results: list[VersionCriterionResult] = Field(description="The answer to each question.")


class ImprovementDecision(BaseModel):
    """The version the team chose, and why. Recording it completes the improvement."""

    version_id: Annotated[str, StringConstraints(min_length=1, max_length=64)] = Field(
        description="The chosen version: a later score run (You revise) or a written version (AI writes)."
    )
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NOTE_MAX)] = Field(
        description="What the team decided about the change and why."
    )


class AiPlan(BaseModel):
    """What an AI writes improvement was asked to do, fixed when it started, and how far it has got."""

    request_id: str = Field(description="The wizard's id for the request, so a repeated start finds this one.")
    format: ContentFormatDefinition = Field(description="The format every version fits: this improvement's own copy.")
    size: ImprovementSize = Field(description="How much work was asked for.")
    rounds: int = Field(ge=1, description="How many rounds of new versions are written.")
    per_round: int = Field(ge=1, description="How many new versions each round asks for.")
    finalists: int = Field(ge=1, description="How many of the best are graded again in the final check.")
    model: str = Field(description="The model that writes and judges, fixed at the start.")
    effort: ModelEffort = Field(description="The effort it judges with.")
    rounds_done: int = Field(default=0, ge=0, description="How many rounds have been written and judged so far.")
    final_check_completed: bool = Field(
        default=False, description="Whether the final check has run, so the best is confirmed."
    )
    job_id: JobId | None = Field(
        default=None, description="The job that carries its progress and cost; none when run in a terminal."
    )


class Improvement(ProjectDocument):
    """One improvement of either kind: a starting version, the versions judged against it, and a decision."""

    id: Annotated[StoredId, id_pattern("imp")] = Field(description="The improvement's id, stored as MongoDB's `_id`.")
    mode: ImprovementMode = Field(description="Who makes the new versions: the team (`human`) or Persona Score (`ai`).")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX)] = Field(
        description='What the team calls it: "Make pricing clear to procurement".'
    )
    goal: Annotated[str, StringConstraints(strip_whitespace=True, max_length=GOAL_MAX)] = Field(
        default="", description="What the change should achieve, in the founder's words. Given to the model as data."
    )
    cards: list[PinnedScorecardRevision] = Field(
        max_length=MAX_SCORECARDS,
        description="The scorecard revisions it is judged with. Empty only for You revise in a terminal workspace "
        "scored with a card file, whose rubric is pinned in the saved score itself.",
    )
    starting_version_id: str | None = Field(
        default=None,
        description="The starting version: a completed score run (You revise), or the founder's own written version "
        "(AI writes), which is optional.",
    )
    best_version_id: str | None = Field(
        default=None, description="An AI improvement's best version so far; final once the last check completes."
    )
    best_score: Score | None = Field(
        default=None, description="That version's score, copied here so a list of improvements needs no versions."
    )
    decision: ImprovementDecision | None = Field(default=None, description="The team's decision, once recorded.")
    created_by: str = Field(default="", description="The ID of the user who started it, where known.")
    ai: AiPlan | None = Field(default=None, description="For AI writes: what it was asked to do and its progress.")

    @model_validator(mode="after")
    def _kind_fits(self) -> Self:
        """An AI improvement has its plan; a You revise one has its starting score and no plan."""
        if (self.mode == ImprovementMode.ai) != (self.ai is not None):
            raise ValueError("An AI improvement needs its plan, and only an AI improvement has one.")
        if self.mode == ImprovementMode.human and self.starting_version_id is None:
            raise ValueError("A You revise improvement needs its starting score.")
        if self.mode == ImprovementMode.ai and not self.cards:
            raise ValueError("An AI improvement is judged with at least one scorecard.")
        return self

    @property
    def plan(self) -> AiPlan:
        """The AI plan, for code that only runs AI improvements."""
        if self.ai is None:
            raise ValueError("This improvement is not written by AI.")
        return self.ai

    @property
    def gradings_each(self) -> int:
        """How many gradings one check of one version takes: one with each scorecard."""
        return len(self.cards)


class Version(ProjectDocument):
    """One piece of content in an AI writes improvement, with every grading it was given."""

    id: Annotated[StoredId, id_pattern("ver")] = Field(description="The version's id, stored as MongoDB's `_id`.")
    improvement_id: ImprovementId = Field(description="The improvement it belongs to.")
    round: int = Field(ge=0, description="The round it was written in, from 1; 0 for the founder's own version.")
    origin: VersionOrigin = Field(description="Where it came from.")
    parent_ids: list[VersionId] = Field(
        default_factory=list[str], description="The earlier versions the writer was shown when writing it."
    )
    idea: str = Field(default="", description="In a few words, what this version tries. Written by the writer.")
    content: dict[str, JsonValue] = Field(description="The content, by field key; it fits the improvement's format.")
    gradings: list[VersionEvaluation] = Field(
        default_factory=list[VersionEvaluation], description="Every grading it was given."
    )
    check_scores: list[Score] = Field(
        default_factory=list[Score], description="Its score in each check that produced one, in order."
    )
    score: Score | None = Field(default=None, description="The mean of its checks' scores; None until one is scored.")
    low: Score | None = Field(default=None, description="Its lowest check's score.")
    high: Score | None = Field(default=None, description="Its highest check's score.")


class VersionPatch(BaseModel):
    """A version's updated gradings and computed totals."""

    gradings: list[VersionEvaluation] = Field(description="All usable gradings.")
    check_scores: list[Score] = Field(description="Totals of each complete check.")
    score: Score | None = Field(description="Mean of the checks.")
    low: Score | None = Field(description="Lowest check.")
    high: Score | None = Field(description="Highest check.")


class Standing(BaseModel):
    """The leading version and progress at the end of a round or the final check."""

    best_version_id: VersionId | None = Field(description="Identity of the leading version, if any.")
    best_score: Score | None = Field(description="Current score of the leading version.")
    final_check_completed: bool = Field(default=False, description="Whether a finalist earned a second grading.")
    rounds_done: int = Field(ge=0, description="Number of completed writing and judging rounds.")


def with_standing(improvement: Improvement, standing: Standing) -> Improvement:
    """The improvement with this standing applied: the leader at the top, the progress in its plan."""
    progress = {"rounds_done": standing.rounds_done, "final_check_completed": standing.final_check_completed}
    plan = {**improvement.plan.model_dump(), **progress}
    leader = {"best_version_id": standing.best_version_id, "best_score": standing.best_score}
    # Validated again, so the standing reads exactly as it will once stored and read back.
    return Improvement.model_validate({**improvement.model_dump(), **leader, "ai": plan})


class ImprovementState(ABC):
    """Where one AI writes improvement keeps its versions while it runs, on either surface."""

    @abstractmethod
    async def versions(self) -> list[Version]:
        """Return the improvement's versions in creation order."""

    @abstractmethod
    async def append(self, version: Version) -> None:
        """Store one new version."""

    @abstractmethod
    async def evaluated(self, version: Version) -> None:
        """Save a version's completed grading and computed score."""

    @abstractmethod
    async def standing(self, standing: Standing) -> None:
        """Save the latest round's standing or the final result."""


class ImprovementRepository(ScopedRepository[Improvement]):
    """Reads and writes a project's improvements of both kinds."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, "improvements", Improvement)

    async def for_request(self, scope: ProjectScope, request_id: str) -> Improvement | None:
        """The AI improvement a wizard's request already started, if any, so a repeated start makes no second one."""
        found = await self._find(scope, {"ai.request_id": request_id})
        return found[0] if found else None

    async def ai_count_since(self, scope: WorkspaceScope, since: datetime) -> int:
        """How many AI improvements the whole workspace has started since `since`, for the daily cap.

        The one read here that spans projects: the cap is the workspace's, and the count reveals nothing of
        any project's contents.
        """
        return await self._coll.count_documents(
            {**scope.filter(), "mode": ImprovementMode.ai.value, "created_at": {"$gte": since}}
        )

    async def record_standing(self, scope: ProjectScope, improvement_id: str, standing: Standing) -> None:
        """Save an AI improvement's leader and progress without rewriting its pinned plan."""
        await self._coll.update_one(
            {**scope.filter(), "_id": improvement_id, "mode": ImprovementMode.ai.value},
            {
                "$set": {
                    "best_version_id": standing.best_version_id,
                    "best_score": standing.best_score,
                    "ai.rounds_done": standing.rounds_done,
                    "ai.final_check_completed": standing.final_check_completed,
                }
            },
        )

    async def decide(self, scope: ProjectScope, improvement_id: str, decision: ImprovementDecision) -> bool:
        """Record the first decision on an improvement in this project. False if one was already recorded."""
        result = await self._coll.update_one(
            {**scope.filter(), "_id": improvement_id, "decision": None},
            {"$set": {"decision": decision.model_dump()}},
        )
        return bool(result.modified_count)


class ImprovementVersionRepository(ScopedRepository[Version]):
    """Reads and writes the written versions of a project's AI improvements."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, "improvement_versions", Version)

    async def ensure_indexes(self) -> None:
        """One improvement's versions are always read together."""
        await super().ensure_indexes()
        await self._coll.create_index([("workspace_id", 1), ("project_id", 1), ("improvement_id", 1)])

    async def agreements(self, scope: ProjectScope, ids: list[str]) -> dict[str, Agreement | None]:
        """Read only the leading versions' checks for the list."""
        if not ids:
            return {}
        rows = self._coll.find({**scope.filter(), "_id": {"$in": ids}}, {"check_scores": 1})
        return {row["_id"]: grading_agreement(row["check_scores"]) async for row in rows}

    async def by_ids(self, scope: ProjectScope, ids: list[str]) -> list[Version]:
        """These versions of the project's improvements, in no particular order."""
        return await self._find(scope, {"_id": {"$in": ids}}) if ids else []

    async def written_counts(self, scope: ProjectScope, improvement_ids: list[str]) -> dict[str, int]:
        """How many versions were written for each of these improvements, not counting the founder's own."""
        if not improvement_ids:
            return {}
        rows = await self._coll.aggregate(
            [
                {"$match": {**scope.filter(), "improvement_id": {"$in": improvement_ids}, "round": {"$gt": 0}}},
                {"$group": {"_id": "$improvement_id", "n": {"$sum": 1}}},
            ]
        )
        return {str(row["_id"]): int(row["n"]) async for row in rows}

    async def for_improvement(self, scope: ProjectScope, improvement_id: str) -> list[Version]:
        """An improvement's versions in the order they were written."""
        return await self._find(scope, {"improvement_id": improvement_id})

    async def gradings_delivered(self, scope: ProjectScope, improvement_id: str) -> int:
        """How many gradings an improvement's versions hold in all: what the workspace is charged for."""
        rows = await self._coll.aggregate(
            [
                {"$match": {"improvement_id": improvement_id, **scope.filter()}},
                {"$group": {"_id": None, "n": {"$sum": {"$size": "$gradings"}}}},
            ]
        )
        return next(iter([int(row["n"]) async for row in rows]), 0)


class RepositoryImprovementState(ImprovementState):
    """Keep every answered grading durable for the hosted job and its wallet settlement."""

    def __init__(
        self, improvement: Improvement, improvements: ImprovementRepository, versions: ImprovementVersionRepository
    ) -> None:
        self._improvement = improvement
        self._improvements = improvements
        self._versions = versions

    async def versions(self) -> list[Version]:
        """Read the persisted versions of this improvement."""
        return await self._versions.for_improvement(self._improvement.scope, self._improvement.id)

    async def append(self, version: Version) -> None:
        """Persist a version belonging to this improvement."""
        if version.improvement_id != self._improvement.id:
            raise ValueError("Version belongs to another improvement.")
        await self._versions.insert(self._improvement.scope, version)

    async def evaluated(self, version: Version) -> None:
        """Persist only the scoring fields of a validated version."""
        if version.improvement_id != self._improvement.id or version.scope != self._improvement.scope:
            raise ValueError("Version belongs to another improvement.")
        checked = Version.model_validate(version.model_dump())
        fields = checked.model_dump(include={"gradings", "check_scores", "score", "low", "high"})
        await self._versions.update(self._improvement.scope, checked.id, VersionPatch.model_validate(fields))

    async def standing(self, standing: Standing) -> None:
        """Persist the leader without rewriting pinned model settings."""
        await self._improvements.record_standing(self._improvement.scope, self._improvement.id, standing)
