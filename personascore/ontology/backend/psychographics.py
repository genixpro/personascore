# pyright: strict
"""Published, attributed observations of how the population in a role tends to think, value and decide.

The counterpart of demographics.py for psychology. A measure describes people in the role as a group, never one
invented person: a trait rating on the publisher's own scale (O*NET work styles, work values and interests) or the
share of a surveyed population that agrees with a statement or names a priority. Qualitative findings about values,
motivations and decision style are ordinary claims of the psychographics section; these are the numbers.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from personascore.ontology.backend.ids import SourceId

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
Number = Annotated[float, Field(allow_inf_nan=False)]
Year = Annotated[int, Field(ge=1900, le=2200)]


class PsychographicDimension(StrEnum):
    """The kinds of psychographic measure Persona Research records."""

    work_style = "work_style"
    """A personal characteristic that matters to how the work is done, such as attention to detail or initiative."""
    work_value = "work_value"
    """What people in the role need from work to be satisfied, such as independence or recognition."""
    interest = "interest"
    """The kinds of activity people in the role are drawn to, such as investigative or enterprising work."""
    attitude = "attitude"
    """How the population stands on a statement: trust in AI, appetite for risk, scepticism of vendors."""
    priority = "priority"
    """A goal or concern the population names when asked what matters most to it."""


class PsychographicScale(BaseModel):
    """The ends of the publisher's rating scale, such as 1 to 5 or 0 to 100."""

    model_config = ConfigDict(extra="forbid")

    low: Number = Field(description="The lowest rating the publisher's scale allows.")
    high: Number = Field(description="The highest rating the publisher's scale allows.")

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.low >= self.high:
            raise ValueError("the low end of a scale must be below its high end")
        return self


class PsychographicMeasure(BaseModel):
    """One published psychographic figure and the population it describes, independent of citation ids."""

    model_config = ConfigDict(extra="forbid")

    dimension: PsychographicDimension = Field(description="What kind of trait the figure measures.")
    trait: Label = Field(description="The trait, value, interest or statement, worded as published.")
    kind: Literal["rating", "share"] = Field(
        description="A rating on the publisher's scale, or the share of the population in percentage points."
    )
    value: Number = Field(description="The published rating or share.")
    scale: PsychographicScale | None = Field(default=None, description="The publisher's scale, for a rating only.")
    population: Label = Field(description="Population described by the publisher.")
    geography: Label = Field(description="Geographic scope as published.")
    year: Year | None = Field(
        default=None, description="The year the figure was published or collected, when the source states it."
    )
    denominator: Annotated[int, Field(gt=0)] | None = Field(default=None, description="Published sample size.")
    coverage: Literal["target", "broader"] = Field(
        description="Whether the population matches the requested audience or is broader."
    )

    @model_validator(mode="after")
    def _on_its_scale(self) -> Self:
        if self.kind == "rating":
            if self.scale is None:
                raise ValueError("a rating needs the publisher's scale")
            if not self.scale.low <= self.value <= self.scale.high:
                raise ValueError("a rating must lie on its scale")
        else:
            if self.scale is not None:
                raise ValueError("a share carries no scale")
            if not 0 <= self.value <= 100:
                raise ValueError("a share is a percentage from 0 to 100")
        return self


class PsychographicObservation(BaseModel):
    """A verified measure, with run-local references to its sources."""

    model_config = ConfigDict(extra="forbid")

    data: PsychographicMeasure = Field(description="Published psychographic measurement.")
    source_ids: list[SourceId] = Field(min_length=1, description="Run-local sources for the measurement.")

    def citations(self) -> set[SourceId]:
        """All sources needed to display or reproduce this observation."""
        return set(self.source_ids)


def scorecard_psychographics(observations: Sequence[PsychographicObservation]) -> list[dict[str, object]]:
    """The measures with enough context for scorecard authoring to interpret them, without run-local ids."""
    return [observation.data.model_dump(mode="json", exclude_none=True) for observation in observations]
