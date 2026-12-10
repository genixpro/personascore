# pyright: strict
"""The optimizer's API shapes: formats and ready-made formats, the price of an optimization, and its results.

A format's fields travel as the stored `FormatField` in both directions, so the builder sends exactly what the
store validates and nothing is described twice. The web app's types are generated from these models
(`pscore generate api-types`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from personascore.general.backend.api.schemas import JobOut, Out
from personascore.general.backend.store.formats import FormatField
from personascore.general.backend.store.optimizations import MAX_SCORECARDS, CandidateEvaluation
from personascore.ontology.backend.credits import CreditText
from personascore.ontology.backend.enums import CandidateOrigin, OptimizationSize
from personascore.ontology.backend.ids import (
    CandidateId,
    ContentFormatId,
    ContentOptimizationId,
    ProjectId,
    ScorecardRevisionId,
    WorkspaceId,
)
from personascore.ontology.backend.measures import Agreement
from personascore.optimizer.backend.templates import LimitSource

Outcome = Literal["better", "within_noise", "not_better"]
"""How the best candidate stands against the founder's own version once both have been checked twice."""


class ContentFormatOut(Out):
    """A format the project saved to use again."""

    id: ContentFormatId = Field(description="The format's id.")
    name: str = Field(description="What it is called.")
    description: str = Field(description="What content of this format is, in a line.")
    fields: list[FormatField] = Field(description="Its fields, in order.")
    updated_at: datetime = Field(description="When it was last saved.")


class ContentFormatCheckOut(Out):
    """A format's fields as they would be kept: every one with its key."""

    fields: list[FormatField] = Field(description="The fields, in the order sent, each with the key code gave it.")


class ContentFormatTemplateOut(Out):
    """A ready-made format, offered at the start of an optimization."""

    id: str = Field(description="The template's fixed name.")
    name: str = Field(description="What it is called.")
    description: str = Field(description="What content of this format is, in a line.")
    use: str = Field(description="When to pick it.")
    limits: LimitSource = Field(description="Where its limits come from: the platform, advice, us, or none.")
    limits_note: str = Field(description="A sentence on its limits.")
    fields: list[FormatField] = Field(description="Its fields, in order.")


class ContentOptimizationQuoteRequest(BaseModel):
    """What an optimization's price depends on."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    scorecard_revision_ids: list[ScorecardRevisionId] = Field(
        min_length=1, max_length=MAX_SCORECARDS, description="The scorecards that would judge the candidates."
    )
    size: OptimizationSize = Field(default=OptimizationSize.standard, description="How much work to do.")
    has_starting: bool = Field(default=False, description="Whether the founder's own version is scored too.")


class ContentOptimizationQuoteOut(Out):
    """The most an optimization can cost, shown before it starts. Gradings not delivered are given back."""

    id: str = Field(description="Single-use quote id, sent back when starting.")
    maximum_credits: CreditText = Field(description="The most it can cost, in credits.")
    shortfall_credits: CreditText = Field(description="How many more credits the workspace needs to start it.")
    workspace_id: WorkspaceId = Field(description="The workspace that owns the balance.")
    gradings: int = Field(description="How many gradings that is: one per candidate, scorecard and check.")
    scorecards: int = Field(description="How many scorecards grade each candidate.")
    candidates: int = Field(description="How many new candidates will be written at most.")
    rounds: int = Field(description="How many rounds they are written in.")


class ContentOptimizationScorecardOut(Out):
    """One scorecard an optimization is judged with."""

    scorecard_revision_id: ScorecardRevisionId = Field(description="The scorecard revision graded with.")
    name: str = Field(description="The scorecard's name when the optimization started.")


class ContentOptimizationOut(Out):
    """An optimization as a list shows it."""

    id: ContentOptimizationId = Field(description="The optimization's id.")
    project_id: ProjectId = Field(description="The project it belongs to.")
    name: str = Field(description="What the founder calls it.")
    goal: str = Field(description="What the content should achieve.")
    format_name: str = Field(description="The name of the format its candidates fit.")
    size: OptimizationSize = Field(description="How much work was asked for.")
    rounds: int = Field(description="How many rounds it writes.")
    rounds_done: int = Field(description="How many rounds are written and judged.")
    final_check_completed: bool = Field(description="Whether the final check has run, so the best is confirmed.")
    scorecards: list[ContentOptimizationScorecardOut] = Field(description="The scorecards it is judged with.")
    best_candidate_id: CandidateId | None = Field(
        description="The best candidate so far; final once the last check completes."
    )
    best_agreement: Agreement | None = Field(
        description="Agreement across complete checks of the leading candidate.",
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    best_score: float | None = Field(description="That candidate's score, 0 to 100.")
    baseline_candidate_id: CandidateId | None = Field(description="The founder's own version, if they gave one.")
    created_at: datetime = Field(description="When it was asked for.")
    job: JobOut = Field(description="How far its work has got.")


class OptimizationCandidateOut(Out):
    """One candidate with everything the scorecards' gradings said about it."""

    id: CandidateId = Field(description="The candidate's id.")
    round: int = Field(description="The round it was written in; 0 for the founder's own version.")
    origin: CandidateOrigin = Field(description="Where it came from.")
    parent_ids: list[CandidateId] = Field(description="The earlier candidates it was written from.")
    idea: str = Field(description="In a few words, what it tries.")
    content: dict[str, JsonValue] = Field(description="The content, by field key.")
    score: float | None = Field(description="Its score, 0 to 100: the mean of its checks. None until judged.")
    low: float | None = Field(description="Its lowest check.")
    high: float | None = Field(description="Its highest check.")
    agreement: Agreement | None = Field(
        description="Agreement across successful gradings of this result.",
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    checks: int = Field(description="How many times it was judged: 2 for a finalist after the final check.")
    gradings: list[CandidateEvaluation] = Field(description="Every grading it was given.")


class ContentOptimizationDetailOut(ContentOptimizationOut):
    """One optimization with its format and every candidate, best first."""

    fields: list[FormatField] = Field(description="The fields of its format, to lay each candidate's content out by.")
    candidates: list[OptimizationCandidateOut] = Field(
        description="Scored candidates best first, then those not yet judged."
    )
    outcome: Outcome | None = Field(
        description="How the best stands against the founder's version: better beyond the judges' noise, within it, "
        "or not better. None with no version of theirs, or before the final check."
    )
