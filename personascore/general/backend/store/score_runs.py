# pyright: strict
"""Scoring runs: the `ScoreRun` model and its repository, `store.score_runs`, for the `score_runs` collection.

A scoring run pins the scorecard revisions requested for one capture. Each evaluation is stored separately;
the run keeps an ordered list of cards and their summaries for the results and history screens.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from personascore.general.backend.config import STANDARD_PANEL, ModelEffort
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.store.evaluations import Score
from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository, read_page
from personascore.general.backend.store.wallet import Tier
from personascore.ontology.backend.enums import Viewport
from personascore.ontology.backend.ids import CaptureId, EvaluationId, JobId, ScorecardId, ScorecardLineageId, id_pattern
from personascore.ontology.backend.scope import OrgScope, ProjectScope
from personascore.ontology.backend.stored import StoredId

COLLECTION = "score_runs"


MAX_RUN_CARDS = 20


class RunCard(BaseModel):
    """A pinned revision and its independent result on this run's capture."""

    card_id: ScorecardId = Field(description="The immutable scorecard revision.")
    lineage: ScorecardLineageId = Field(description="The card shared by every revision.")
    name: str = Field(description="The scorecard name at that revision.")
    version: int = Field(ge=1, description="The revision number within the card's lineage.")
    evaluation_id: EvaluationId | None = Field(default=None, description="The evaluation once this card has been graded.")
    score: Score | None = Field(default=None, description="The mean score across valid repeats.")
    low: Score | None = Field(default=None, description="The lowest valid repeat.")
    high: Score | None = Field(default=None, description="The highest valid repeat.")
    error: str | None = Field(default=None, description="Why the card failed to produce a score.")


class NativeSource(BaseModel):
    """Immutable native version and its human-readable name."""

    kind: Literal["document"] = Field(default="document", description="Source kind.")
    document_id: str = Field(description="Original upload version used to produce the evidence.")
    filename: str = Field(description="User-supplied native filename.")


class WebSource(BaseModel):
    """Website submitted through the guarded capture pipeline."""

    kind: Literal["web"] = Field(default="web", description="Source kind.")
    url: str = Field(description="Submitted web page address.")


class ScoreRun(ProjectDocument):
    """One request to score a site. `created_at` is when it was asked for."""

    id: Annotated[StoredId, id_pattern("run")] = Field(description="The run's id, stored as MongoDB's `_id`.")
    document: NativeSource | None = Field(default=None, description="Native source version when a file was selected.")
    subject: str | None = Field(default=None, description="Optional stable comparison label supplied by the author.")
    job_id: JobId = Field(description="The job that carries the run's progress and cost.")
    has_cover: bool = Field(
        default=False,
        description="Whether a first-page preview is available.",
        json_schema_extra={"x-response-optional": True},
    )
    url: str = Field(description="The page being scored.")
    viewport: Viewport = Field(default=Viewport.desktop, description="The screen size it is captured and judged at.")
    judge_id: str | None = Field(default=None, description="Workspace Judge selected for this quote or run.")
    judge_name: str | None = Field(default=None, description="Judge display name when the work was quoted.")
    judge_revision: int | None = Field(default=None, description="Workspace definition revision at quotation.")
    price_version: str | None = Field(default=None, description="Published pricing snapshot at quotation.")
    judge: JudgeConfiguration | None = Field(default=None, description="Grading configuration pinned at quotation.")
    tier: Tier = Field(default="standard", description="Grading tier used for this run.")
    model: str | None = Field(default=None, description="Pinned grading model for billed runs.")
    effort: ModelEffort | None = Field(default=None, description="Pinned grading effort.")
    repeats: int | None = Field(default=None, description="Quoted grading repeats.")
    grading_criteria_per_call: int | None = Field(
        default=None, ge=1, description="Pinned criteria per request. Older runs use the full scorecard per request."
    )
    passing_score: Literal[50, 60] = Field(default=60, description="Passing mark pinned when the run starts.")
    scorecard_ids: list[ScorecardId] = Field(
        default_factory=list, description="Exact scorecard revisions in the order selected for this capture."
    )
    cards: list[RunCard] = Field(default_factory=list, description="Ordered card summaries for run and history views.")
    capture_id: CaptureId | None = Field(default=None, description="The capture that was graded, once taken.")
    created_by: str = Field(description="The uid of the user who asked for it.")

    @property
    def effective_judge(self) -> JudgeConfiguration | None:
        """Recover Standard's known terms for comparisons across the configuration rollout."""
        if self.judge:
            return self.judge
        if self.model == STANDARD_PANEL and self.effort and self.grading_criteria_per_call:
            return JudgeConfiguration.standard_terms(self.effort, self.grading_criteria_per_call)
        return None


class RunPatch(BaseModel):
    """Scoring progress recorded as the worker completes evidence and card summaries."""

    has_cover: bool = Field(default=False, description="Whether a first-page preview is available.")
    capture_id: CaptureId | None = Field(default=None, description="The ID of the attached capture.")
    cards: list[RunCard] = Field(default_factory=list, description="The current per-card summaries.")


class ScoreRunRepository(ScopedRepository[ScoreRun]):
    """Reads and writes a project's scoring runs."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, ScoreRun)

    async def ensure_indexes(self) -> None:
        """Serve bounded pages without scanning other workspaces' runs."""
        await super().ensure_indexes()
        await self._coll.create_index([("org_id", 1), ("project_id", 1), ("_id", 1)])
        await self._coll.create_index([("org_id", 1), ("project_id", 1), ("scorecard_ids", 1)])
        await self._coll.create_index([("org_id", 1), ("project_id", 1), ("capture_id", 1)])

    async def for_scorecards(self, scope: ProjectScope, scorecard_ids: list[str]) -> list[ScoreRun]:
        """The project's runs graded with any of these scorecard revisions, newest first.

        A run pins the revision it graded with, so a card's history is asked for by every revision of its lineage
        (`ScorecardRepository.revision_ids`). Runs with no card are never included.
        """
        return await self._find(scope, {"scorecard_ids": {"$in": scorecard_ids}}, newest_first=True)

    async def list_card_runs(self, scope: ProjectScope) -> list[ScoreRun]:
        """List runs using standalone scorecards, newest first."""
        return await self._find(scope, {"scorecard_ids.0": {"$exists": True}}, newest_first=True)

    async def page(self, scope: ProjectScope, cursor: str | None, limit: int) -> tuple[list[ScoreRun], str | None]:
        """Page through standalone-card runs, leaving historical persona runs out of pagination."""
        return await read_page(scope, self._coll, ScoreRun, cursor, limit, where={"scorecard_ids.0": {"$exists": True}})

    async def latest_card_results(
        self, scope: ProjectScope, lineage: str | None = None
    ) -> dict[str, tuple[str, datetime, RunCard, str]]:
        """Fetch one usable score per card, across its revisions and any panels."""
        rows = await self._coll.aggregate(
            [
                {"$match": {**scope.filter(), "scorecard_ids.0": {"$exists": True}}},
                {"$unwind": "$cards"},
                {"$match": {"cards.score": {"$type": "number"}, **({"cards.lineage": lineage} if lineage else {})}},
                {"$sort": {"created_at": -1, "_id": -1}},
                {
                    "$group": {
                        "_id": "$cards.lineage",
                        "run_id": {"$first": "$_id"},
                        "created_at": {"$first": "$created_at"},
                        "url": {"$first": "$url"},
                        "document": {"$first": "$document"},
                        "card": {"$first": "$cards"},
                    }
                },
            ]
        )
        return {
            row["_id"]: (
                row["run_id"],
                row["created_at"],
                RunCard.model_validate(row["card"]),
                row["document"]["filename"] if row.get("document") else row["url"],
            )
            async for row in rows
        }

    async def count_since(self, scope: OrgScope, since: datetime) -> int:
        """How many runs the whole organization has started since `since`, for the daily cap.

        The one read here that spans projects: the cap is the organization's, and the count reveals nothing of
        any project's contents.
        """
        return await self._coll.count_documents({**scope.filter(), "created_at": {"$gte": since}})

    async def uses_capture(self, scope: ProjectScope, uid: str) -> bool:
        """Check ownership before expiring unclaimed preparation artifacts."""
        return await self._coll.find_one({**scope.filter(), "capture_id": uid}, {"_id": 1}) is not None

    async def mark_cover(self, scope: ProjectScope, uid: str) -> None:
        """Publish a migrated cover in all history rows sharing this evidence."""
        await self._coll.update_many({**scope.filter(), "capture_id": uid}, {"$set": {"has_cover": True}})
