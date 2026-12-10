# pyright: strict
"""Improve's API shapes: formats and ready-made formats, the price of AI writes, and improvements of both kinds.

A format's fields travel as the stored `FormatField` in both directions, so the builder sends exactly what the
store validates and nothing is described twice. The web app's types are generated from these models
(`pscore generate api-types`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints

from personascore.general.backend.api.schemas import AddressedOut, JobOut, Out
from personascore.general.backend.store.formats import FormatField
from personascore.general.backend.store.improvements import (
    GOAL_MAX,
    MAX_SCORECARDS,
    NAME_MAX,
    ImprovementDecision,
    VersionEvaluation,
)
from personascore.improvements.backend.templates import LimitSource
from personascore.ontology.backend.credits import CreditText
from personascore.ontology.backend.enums import ImprovementMode, ImprovementSize, VersionOrigin
from personascore.ontology.backend.ids import ContentFormatId, ProjectId, ScorecardRevisionId, ScoreRunId, WorkspaceId
from personascore.ontology.backend.measures import Agreement

Outcome = Literal["better", "within_noise", "not_better"]
"""How a version stands against the starting version: better beyond the judges' noise, within it, or not better."""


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
    """A ready-made format, offered at the start of an improvement."""

    id: str = Field(description="The template's fixed name.")
    name: str = Field(description="What it is called.")
    description: str = Field(description="What content of this format is, in a line.")
    use: str = Field(description="When to pick it.")
    limits: LimitSource = Field(description="Where its limits come from: the platform, advice, us, or none.")
    limits_note: str = Field(description="A sentence on its limits.")
    fields: list[FormatField] = Field(description="Its fields, in order.")


class AiQuoteRequest(BaseModel):
    """What an improvement's price depends on."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    scorecard_revision_ids: list[ScorecardRevisionId] = Field(
        min_length=1, max_length=MAX_SCORECARDS, description="The scorecards that would judge the versions."
    )
    size: ImprovementSize = Field(default=ImprovementSize.standard, description="How much work to do.")
    has_starting: bool = Field(default=False, description="Whether the founder's own version is scored too.")


class AiQuoteOut(Out):
    """The most an improvement can cost, shown before it starts. Gradings not delivered are given back."""

    id: str = Field(description="Single-use quote id, sent back when starting.")
    maximum_credits: CreditText = Field(description="The most it can cost, in credits.")
    shortfall_credits: CreditText = Field(description="How many more credits the workspace needs to start it.")
    workspace_id: WorkspaceId = Field(description="The workspace that owns the balance.")
    gradings: int = Field(description="How many gradings that is: one per version, scorecard and check.")
    scorecards: int = Field(description="How many scorecards grade each version.")
    versions: int = Field(description="How many new versions will be written at most.")
    rounds: int = Field(description="How many rounds they are written in.")


class ImprovementCardOut(Out):
    """One scorecard an improvement is judged with."""

    scorecard_revision_id: ScorecardRevisionId = Field(description="The scorecard revision graded with.")
    name: str = Field(description="The scorecard's name when the improvement started.")


class AiProgressOut(Out):
    """What an AI writes improvement was asked to do and how far it has got."""

    format_name: str = Field(description="The name of the format its versions fit.")
    size: ImprovementSize = Field(description="How much work was asked for.")
    rounds: int = Field(description="How many rounds it writes.")
    rounds_done: int = Field(description="How many rounds are written and judged.")
    final_check_completed: bool = Field(description="Whether the final check has run, so the best is confirmed.")
    job: JobOut | None = Field(description="How far its work has got; none for one run in a terminal.")


class ImprovementOut(AddressedOut):
    """An improvement of either kind, as the Improve list shows it."""

    project_id: ProjectId = Field(description="The project it belongs to.")
    mode: ImprovementMode = Field(description="Who makes the new versions: the team (`human`) or Persona Score (`ai`).")
    name: str = Field(description="What the team calls it.")
    goal: str = Field(description="What the change should achieve.")
    scorecards: list[ImprovementCardOut] = Field(description="The scorecards it is judged with.")
    starting_version_id: str | None = Field(
        description="The starting version: a score run (You revise) or the founder's own written version (AI writes)."
    )
    starting_score: float | None = Field(description="The starting version's score, 0 to 100, once it has one.")
    best_version_id: str | None = Field(
        description="The best later version so far; for AI writes, final once the last check completes."
    )
    best_score: float | None = Field(description="That version's score, 0 to 100.")
    best_agreement: Agreement | None = Field(
        description="Agreement across complete checks of the leading written version.",
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    version_count: int = Field(description="How many later versions there are, not counting the starting version.")
    decision: ImprovementDecision | None = Field(description="The team's decision, once recorded.")
    created_at: datetime = Field(description="When it was started.")
    ai: AiProgressOut | None = Field(description="For AI writes: its plan and progress. Null for You revise.")


class VersionOut(Out):
    """One version of an improvement, of either kind, with what its scorecards said."""

    id: str = Field(description="The version's id: a score run (You revise) or a written version (AI writes).")
    origin: VersionOrigin = Field(description="Where it came from.")
    label: str = Field(description="What it is in a few words: what a written version tries, or the scored page.")
    score: float | None = Field(description="Its score, 0 to 100: the mean of its checks. None until judged.")
    low: float | None = Field(description="Its lowest check.")
    high: float | None = Field(description="Its highest check.")
    agreement: Agreement | None = Field(
        description="Agreement across successful gradings of this result.",
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    checks: int = Field(description="How many times it was judged: 2 for a finalist after the final check.")
    created_at: datetime = Field(description="When it was written or scored.")
    round: int = Field(description="The round it was written in; 0 for the starting version or a scored page.")
    parent_ids: list[str] = Field(description="The earlier versions it was written from.")
    content: dict[str, JsonValue] | None = Field(description="A written version's content, by field key.")
    gradings: list[VersionEvaluation] = Field(description="Every grading a written version was given.")


class ImprovementDetailOut(ImprovementOut):
    """One improvement with every version, best first."""

    fields: list[FormatField] = Field(description="For AI writes, the fields to lay each version's content out by.")
    versions: list[VersionOut] = Field(
        description="The starting version and every later one: scored versions best first, then those not yet judged."
    )
    outcome: Outcome | None = Field(
        description="How the best stands against the starting version. For AI writes, only after the final check."
    )


class HumanImprovementRequest(BaseModel):
    """Start a You revise improvement from a completed score."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX)] = Field(
        description='What to call it: "Make pricing clear to procurement".'
    )
    goal: Annotated[str, StringConstraints(strip_whitespace=True, max_length=GOAL_MAX)] = Field(
        default="", description="What the change should achieve."
    )
    starting_version_id: ScoreRunId = Field(description="A completed score run with one scorecard: the starting version.")
