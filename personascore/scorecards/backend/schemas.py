# pyright: strict
"""The scorecards module's request and response shapes: scoring runs, their progress and their results."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from personascore.general.backend.api.schemas import AddressedOut, JobOut, Out
from personascore.general.backend.llm.artwork import THUMBNAIL_PATTERN
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.store.evaluations import Score
from personascore.general.backend.store.score_runs import MAX_RUN_CARDS, NativeSource, WebSource
from personascore.general.backend.store.scorecards import Criterion, ScorecardAuthoringSource, SharedPersonaVersion
from personascore.ontology.backend.character import PersonaCharacter
from personascore.ontology.backend.enums import CardOrigin, CardTemplate, PersonaColor
from personascore.ontology.backend.ids import (
    EvaluationId,
    PersonaId,
    ProjectId,
    ScorecardDraftId,
    ScorecardId,
    ScorecardRevisionId,
    ScoreRunId,
)
from personascore.ontology.backend.measures import Agreement
from personascore.ontology.backend.persona_reference import PersonaReference
from personascore.ontology.backend.scoring_input import ScoringInput, WebScoringInput
from personascore.sites.backend.schemas import ScoringEvidenceOut


class CriterionResultOut(Out):
    """One criterion's result across an evaluation's repeats."""

    agreement: Agreement | None = Field(
        description="Agreement across successful gradings of this result.",
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    criterion_id: str = Field(description="The criterion's id on the scorecard.")
    criterion_title: str = Field(description="The criterion title at the evaluated revision.")
    weight: float = Field(description="How much the criterion counts in the total, relative to the others.")
    score: float = Field(description="The mean of the repeats' scores, 0 to 100.")
    low: float = Field(description="The lowest score any repeat gave.")
    high: float = Field(description="The highest score any repeat gave.")
    page: int = Field(description="The one-based PDF page of the capture the judgment rests on.")
    evidence: str = Field(description="What the grader saw there, or the specific thing that is missing.")
    improvement: str = Field(description="One change to the page that would raise this score.")


class ScorecardEvaluationOut(Out):
    """The independent result of applying an immutable scorecard to one capture."""

    id: EvaluationId = Field(description="The evaluation's id.")
    scorecard_revision_id: ScorecardRevisionId = Field(description="The exact scorecard revision used.")
    agreement: Agreement | None = Field(
        description="Agreement across successful gradings of this result.",
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    model: str = Field(description="The grading model used for comparison.")
    score: float | None = Field(
        default=None, description="The mean of the repeats' weighted totals; null if grading failed."
    )
    low: float | None = Field(default=None, description="The lowest repeat's total.")
    high: float | None = Field(default=None, description="The highest repeat's total.")
    sample_scores: list[float] = Field(description="Weighted score of each complete sample, in execution order.")
    repeats: int = Field(description="How many usable samples the result rests on.")
    criterion_results: list[CriterionResultOut] = Field(description="Each criterion's result, in the card's order.")
    error: str | None = Field(default=None, description="Why there is no score; null when there is one.")


class RunCardOut(Out):
    """A pinned scorecard revision and its evaluation summary, including pending results."""

    scorecard_revision_id: ScorecardRevisionId = Field(description="The immutable scorecard revision.")
    scorecard_id: ScorecardId = Field(description="The scorecard identity shared by every revision.")
    name: str = Field(description="The scorecard name at that revision.")
    revision_number: int = Field(ge=1, description="The revision number of the scorecard.")
    evaluation_id: EvaluationId | None = Field(default=None, description="The evaluation id, once graded.")
    score: Score | None = Field(default=None, description="The mean score across valid repeats.")
    low: Score | None = Field(default=None, description="The lowest score across valid repeats.")
    high: Score | None = Field(default=None, description="The highest score across valid repeats.")
    error: str | None = Field(default=None, description="Why the evaluation failed to produce a score.")
    agreement: Agreement | None = Field(
        description="Agreement across successful gradings of this result.",
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    url_segment: str | None = Field(default=None, description="The browser address of the pinned revision.")


class ScoreRunOut(AddressedOut):
    """One capture request with the selected scorecards and their results so far."""

    id: ScoreRunId = Field(description="The run's id.")
    project_id: ProjectId = Field(description="The project it belongs to.")
    scoring_input: NativeSource | WebSource = Field(description="The exact web page or native document scored.")
    has_cover: bool = Field(
        default=False,
        description="Whether a first-page preview is available.",
        json_schema_extra={"x-response-optional": True},
    )
    judge_name: str | None = Field(
        default=None, description="Quoted Judge name.", json_schema_extra={"x-response-optional": True}
    )
    judge: JudgeConfiguration | None = Field(
        default=None, description="Pinned Judge settings.", json_schema_extra={"x-response-optional": True}
    )
    judge_id: str = Field(default="standard", description="Judge selected for this run.")
    passing_score: Literal[50, 60] = Field(
        default=60, description="The pinned passing mark for this run.", json_schema_extra={"x-response-optional": True}
    )
    created_at: datetime = Field(description="When the run was requested (UTC).")
    job: JobOut = Field(description="The run's progress.")
    scorecard_revision_ids: list[ScorecardRevisionId] = Field(description="Exact scorecard revisions in selection order.")
    evaluation_summaries: list[RunCardOut] = Field(description="The independent evaluation summaries in selection order.")


class ScoreRunDetailOut(ScoreRunOut):
    """The run, its shared capture and the detailed evaluations made so far."""

    evidence: ScoringEvidenceOut | None = Field(default=None, description="Scoring evidence, once prepared.")
    evaluations: list[ScorecardEvaluationOut] = Field(description="The evaluations in card selection order.")


# A request body, so a plain BaseModel: `Out`'s defaults-are-present rule only describes responses.
class RunRequest(BaseModel):
    """The body of POST /api/projects/{project_id}/score-runs."""

    model_config = ConfigDict(extra="forbid")
    judge_id: str | None = Field(default=None, description="Saved workspace Judge. Omit for the default.")
    quote_id: str | None = Field(default=None, description="Quoted work to reserve.")

    scoring_input: ScoringInput = Field(default_factory=WebScoringInput, description="Web page or prepared document.")


class ScorecardRunCreate(RunRequest):
    """The app uses the internal identity of each selected revision."""

    comparison_label: str | None = Field(
        default=None, min_length=1, max_length=500, description="Stable comparison label for revisions."
    )
    scorecard_revision_ids: list[ScorecardRevisionId] = Field(
        min_length=1, max_length=MAX_RUN_CARDS, description="Current scorecard revision ids in selection order."
    )


class SourcePersonaOut(Out):
    """A persona associated with the card's source."""

    persona_id: PersonaId | None = Field(default=None, description="The project persona id, when local.")
    persona_ref: PersonaReference | None = Field(default=None, description="The authoring persona reference.")
    name: str = Field(description="The persona's name.")
    color: PersonaColor | None = Field(description="Permanent identity color of a project persona.")
    character: PersonaCharacter | None = Field(description="Persona identity when its portrait is ready.")


class LastScoreOut(Out):
    """A card's most recent standalone score, from whichever of its revisions graded it."""

    run_id: ScoreRunId = Field(description="The run that produced it, to open its result.")
    score: float = Field(description="The mean score across valid repeats.")
    low: float | None = Field(default=None, description="The lowest valid repeat.")
    high: float | None = Field(default=None, description="The highest valid repeat.")
    agreement: Agreement | None = Field(
        description="Agreement across successful gradings of this result.",
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    source_label: str | None = Field(
        description="Evaluated URL or document filename.", default=None, json_schema_extra={"x-response-optional": True}
    )
    revision_number: int | None = Field(
        description="The evaluated scorecard revision.", default=None, json_schema_extra={"x-response-optional": True}
    )
    scored_at: datetime = Field(description="When that run was asked for (UTC).")


class CardListing(Out):
    """One scorecard at its current revision, as the library lists it."""

    scorecard_id: ScorecardId = Field(description="Stable identity shared by every revision.")
    scorecard_revision_id: ScorecardRevisionId = Field(description="Exact revision represented by this response.")
    current_revision_id: ScorecardRevisionId = Field(description="Newest revision of this scorecard.")
    revision_number: int = Field(description="Revision number of the selected definition, starting at one.")
    url_segment: str = Field(description="Canonical browser URL component.")
    name: str = Field(description="What the card is called.")
    description: str | None = Field(description="What the card measures, in the founder's words; null if not given.")
    authoring_source: ScorecardAuthoringSource = Field(description="The optional source used to author the card.")
    source_personas: list[SourcePersonaOut] = Field(
        description="The personas the card names, or its committee's members, that are still in the project."
    )
    committee_name: str | None = Field(description="The name of the source committee when available.")
    shared_versions: list[SharedPersonaVersion] = Field(default_factory=list, description="Approved versions used.")
    origin: CardOrigin = Field(description="How the card's first revision was made.")
    template: CardTemplate | None = Field(description="The template the card started from, if any.")
    criteria_count: int = Field(description="How many questions the card asks.")
    archived: bool = Field(description="Hidden from the library and from scoring.")
    created_at: datetime = Field(description="When this revision was written (UTC): when the card last changed.")
    avatar: str | None = Field(
        pattern=THUMBNAIL_PATTERN,
        description="The icon the card is recognised by, as a small square WebP data address; null until it is drawn. "
        "Every revision of a card has the same one.",
    )
    avatar_job: JobOut | None = Field(
        description="The newest job drawing the avatar, while the card has none: under way, or failed. Null once the "
        "card has its avatar, and when none was ever asked for."
    )
    last_score: LastScoreOut | None = Field(
        default=None,
        description="The most recent usable score with any revision of the card; null if it has none. Filled in "
        "the library's list only: a card's own page reads its history from the runs.",
    )


class CardDetail(CardListing):
    """One immutable revision of a card, with its questions and a link to the current revision."""

    persona_name: str | None = Field(
        description="The first named persona's name, for screens that show one persona; null if absent."
    )
    character: PersonaCharacter | None = Field(description="The first named persona's identity, when ready.")
    criteria: list[Criterion] = Field(description="Weighted questions in grading order.")


class TemplateOut(Out):
    """A fixed template a card can start from."""

    template: CardTemplate = Field(description="The template's name.")
    name: str = Field(description="What the template is called.")
    visit: str = Field(description="The visit the grader imagines with this template.")
    criteria: list[Criterion] = Field(description="The template's questions, weights and anchors.")


RequestId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
"""A client-chosen id for one create request, so a retried submit makes one card."""


class CardEdit(BaseModel):
    """Rename a card or publish a calibrated draft as its next revision."""

    model_config = ConfigDict(extra="forbid")
    base_scorecard_revision_id: ScorecardRevisionId = Field(description="Current revision the author started from.")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = Field(
        default=None, description="New display name for a rename."
    )
    draft_id: ScorecardDraftId | None = Field(default=None, description="Completed draft to publish as this revision.")


class CardCreate(BaseModel):
    """A new scorecard, as the wizard submits it."""

    model_config = ConfigDict(extra="forbid")
    request_id: RequestId = Field(description="The wizard's id for this draft, so a retried submit makes one card.")
    origin: Literal[CardOrigin.described, CardOrigin.template] = Field(description="How the card was made in the wizard.")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] = Field(
        description="What the card is called."
    )
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = Field(
        default=None, description="What the card measures, in the founder's words."
    )
    authoring_source: ScorecardAuthoringSource = Field(description="The optional source used to author the card.")
    template: CardTemplate | None = Field(default=None, description="The template it started from, if any.")
    draft_id: ScorecardDraftId | None = Field(default=None, description="Completed calibrated draft for a described card.")


class DraftOut(Out):
    """A proposal of a described card's questions: its job, and the questions once the job is done."""

    job: JobOut = Field(description="The proposal's progress.")
    draft_id: ScorecardDraftId | None = Field(description="Completed calibrated draft, once available.")
    criteria: list[Criterion] | None = Field(description="The proposed questions, checked by code; null until done.")


class ArchiveChange(BaseModel):
    """Archive a card, or restore an archived one."""

    model_config = ConfigDict(extra="forbid")
    archived: bool = Field(description="True to archive, false to restore.")
