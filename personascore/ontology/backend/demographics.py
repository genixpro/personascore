# pyright: strict
"""Quantitative, attributed observations about the population a persona represents."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from personascore.ontology.backend.ids import SourceId
from personascore.ontology.backend.measures import ResearchConfidence

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
Number = Annotated[float, Field(allow_inf_nan=False)]
Year = Annotated[int, Field(ge=1900, le=2200)]
Share = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]


class DemographicMetric(StrEnum):
    """The demographic measures supported by Persona Research."""

    age = "age"
    sex = "sex"
    gender = "gender"
    education = "education"
    seniority = "seniority"
    team_size = "team_size"
    employer_industry = "employer_industry"
    employer_size = "employer_size"
    pay = "pay"
    employment_count = "employment_count"
    employment_outlook = "employment_outlook"


class DemographicInterval(BaseModel):
    """Published uncertainty or the bounds implied by partial audience data."""

    lower: Number = Field(description="Inclusive lower bound in the same units as the observation.")
    upper: Number = Field(description="Inclusive upper bound in the same units as the observation.")
    kind: Literal["confidence", "model_range", "published_range"] = Field(
        description="The shape or interpretation of these data."
    )
    level: Annotated[float, Field(gt=0, lt=100)] | None = Field(
        default=None, description="Publisher confidence level as a percentage when applicable."
    )

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.lower > self.upper or (self.kind == "confidence") != (self.level is not None):
            raise ValueError("interval bounds and confidence level must match the interval type")
        return self


class DemographicGroup(BaseModel):
    """One category or inclusive numeric band, with its share and reporting state."""

    model_config = ConfigDict(extra="forbid")

    label: Label = Field(description="Group label as published.")
    value: Share | None = Field(description="Share in percentage points, or null when unavailable.")
    state: Literal["reported", "missing", "suppressed", "modeled"] = Field(
        default="reported", description="Whether the value was published, modeled, unavailable, or suppressed."
    )
    lower_age_or_size: Annotated[int, Field(ge=0)] | None = Field(
        default=None, description="Inclusive lower bound in years or people."
    )
    upper_age_or_size: Annotated[int, Field(ge=0)] | None = Field(
        default=None, description="Inclusive upper bound, or null for an open band."
    )
    interval: DemographicInterval | None = Field(
        default=None, description="Bounds supplied by the publisher or derived by the model."
    )

    @model_validator(mode="after")
    def _valid_group(self) -> Self:
        if (self.state in {"reported", "modeled"}) != (self.value is not None):
            raise ValueError("only reported and modeled groups carry values")
        if self.interval is not None and (
            self.value is None or not 0 <= self.interval.lower <= self.value <= self.interval.upper <= 100
        ):
            raise ValueError("share must lie within its interval")
        if self.upper_age_or_size is not None and (
            self.lower_age_or_size is None or self.upper_age_or_size < self.lower_age_or_size
        ):
            raise ValueError("invalid inclusive band")
        if (self.state == "modeled") != (self.interval is not None and self.interval.kind == "model_range"):
            raise ValueError("modeled groups require a model range")
        return self


class DemographicValue(BaseModel):
    """A published numerical value with optional published uncertainty."""

    model_config = ConfigDict(extra="forbid")

    value: Number = Field(description="Published numeric value.")
    interval: DemographicInterval | None = Field(
        default=None, description="Bounds supplied by the publisher or derived by the model."
    )

    @model_validator(mode="after")
    def _within_interval(self) -> Self:
        if self.interval and (
            self.interval.kind == "model_range" or not self.interval.lower <= self.value <= self.interval.upper
        ):
            raise ValueError("published value must lie within its published interval")
        return self


class DemographicPoint(DemographicValue):
    """Employment change for one year, relative to the forecast baseline."""

    year: Year = Field(description="Projection year.")


class DemographicMeasure(BaseModel):
    """The publisher's measurement and its population, independent of citation IDs."""

    model_config = ConfigDict(extra="forbid")

    metric: DemographicMetric = Field(description="Demographic measure.")
    population: Label = Field(description="Population described by the publisher.")
    geography: Label = Field(description="Geographic scope as published.")
    start_year: Year = Field(description="First year of the reporting period.")
    end_year: Year | None = Field(default=None, description="Last year when the reporting period spans multiple years.")
    denominator: Annotated[int, Field(gt=0)] | None = Field(
        default=None, description="Published denominator when available."
    )
    coverage: Literal["target", "broader"] = Field(
        description="Whether the population matches the requested audience or is broader."
    )

    @model_validator(mode="after")
    def _valid_period(self) -> Self:
        if self.end_year is not None and self.end_year < self.start_year:
            raise ValueError("invalid reporting period")
        return self


class DemographicDistribution(DemographicMeasure):
    """Disjoint groups sharing a denominator. Values are percentage points."""

    kind: Literal["bands", "categories"] = Field(description="The shape or interpretation of these data.")
    groups: list[DemographicGroup] = Field(
        min_length=1, max_length=130, description="Published and modeled groups in this distribution."
    )
    complete: bool = Field(description="Whether all categories and their shares are represented.")
    # Published decimal precision determines how far a complete sum may be from 100.
    precision: Annotated[int, Field(ge=0, le=4)] = Field(default=0, description="Decimal places in the published shares.")

    @model_validator(mode="after")
    def _valid_distribution(self) -> Self:
        bands = self.metric in {DemographicMetric.age, DemographicMetric.team_size, DemographicMetric.employer_size}
        if self.metric in NUMERIC_METRICS or bands != (self.kind == "bands"):
            raise ValueError("metric does not match distribution shape")
        if len({group.label.casefold() for group in self.groups}) != len(self.groups):
            raise ValueError("group labels must be unique")
        # An open-ended band can only be last because it overlaps every later boundary.
        if bands:
            last_upper: float = -1
            for group in self.groups:
                lower = group.lower_age_or_size
                if lower is None or lower <= last_upper:
                    raise ValueError("bands must be ordered and disjoint")
                last_upper = group.upper_age_or_size if group.upper_age_or_size is not None else float("inf")
        elif any(group.lower_age_or_size is not None for group in self.groups):
            raise ValueError("categorical distributions cannot contain numeric bands")
        # Rounding error can accumulate independently in every published cell.
        total = sum(group.value or 0 for group in self.groups)
        rounding = len(self.groups) * 0.5 * 10**-self.precision
        if total > 100 + rounding + 1e-8:
            raise ValueError("reported shares exceed 100%")
        if self.complete and (any(group.value is None for group in self.groups) or abs(total - 100) > rounding + 1e-8):
            raise ValueError("complete distributions must total 100% within published rounding")
        if not any(group.value is not None for group in self.groups):
            raise ValueError("distribution needs a reported share")
        return self


NUMERIC_METRICS = {DemographicMetric.pay, DemographicMetric.employment_count, DemographicMetric.employment_outlook}


class DemographicStatistic(DemographicMeasure, DemographicValue):
    """A published pay or employment statistic."""

    kind: Literal["statistic"] = Field(description="The shape or interpretation of these data.")
    unit: Literal["currency", "people"] = Field(description="Units of the published statistic.")
    statistic: Literal["median", "mean", "count"] = Field(description="The summary statistic reported by the source.")
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] | None = Field(
        default=None, description="ISO 4217 code for pay data."
    )
    pay_period: Literal["hour", "week", "month", "year"] | None = Field(
        default=None, description="Time unit used to report the wage."
    )

    @model_validator(mode="after")
    def _valid_statistic(self) -> Self:
        if self.value < 0 or (self.interval is not None and self.interval.lower < 0):
            raise ValueError("pay and employment must be nonnegative")
        if self.metric == DemographicMetric.pay and (
            self.unit == "currency" and self.currency and self.pay_period and self.statistic in {"mean", "median"}
        ):
            return self
        if self.metric == DemographicMetric.employment_count and (
            self.unit == "people" and self.statistic == "count" and self.currency is None and self.pay_period is None
        ):
            return self
        raise ValueError("statistic and units must match the metric")


class DemographicForecast(DemographicMeasure, DemographicValue):
    """A published projection of employment change from a specified baseline."""

    kind: Literal["forecast"] = Field(description="The shape or interpretation of these data.")
    unit: Literal["percent_change"] = Field(description="Units of the published statistic.")
    base_year: Year = Field(description="Baseline for the percentage change.")
    horizon_year: Year = Field(description="Final year of the projection.")
    series: list[DemographicPoint] = Field(
        default_factory=list[DemographicPoint],
        max_length=100,
        description="Published intermediate projections relative to the same baseline.",
    )

    @model_validator(mode="after")
    def _valid_forecast(self) -> Self:
        if (
            self.metric != DemographicMetric.employment_outlook
            or self.base_year >= self.horizon_year
            or self.value < -100
            or (self.interval is not None and self.interval.lower < -100)
        ):
            raise ValueError("invalid employment forecast")
        years = [point.year for point in self.series]
        if years != sorted(set(years)) or any(not self.base_year <= year <= self.horizon_year for year in years):
            raise ValueError("forecast years must be ordered and within the horizon")
        if any(point.value < -100 or (point.interval is not None and point.interval.lower < -100) for point in self.series):
            raise ValueError("invalid employment change")
        return self


# Bands and categories share their fields and validation.
DemographicData = Annotated[
    DemographicDistribution | DemographicStatistic | DemographicForecast, Field(discriminator="kind")
]


class DemographicModel(BaseModel):
    """The published reference distribution used to allocate unknown shares."""

    method: Literal["reference_proportional_v1"] = Field(
        default="reference_proportional_v1", description="Versioned estimation method."
    )
    confidence: ResearchConfidence | None = Field(
        description="Model assessment of how strongly the evidence supports this statement or estimate.",
        default=None,
        exclude_if=lambda value: value is None,
    )
    reference: DemographicDistribution = Field(description="Broader published distribution used to model missing shares.")
    reference_source_ids: list[SourceId] = Field(
        min_length=1, description="Run-local sources for the reference distribution."
    )


class DemographicObservation(BaseModel):
    """A verified measure, with run-local references to its sources."""

    proxy_confidence: ResearchConfidence | None = Field(
        description="Model assessment of this reference population as a proxy for the target audience.",
        default=None,
        exclude_if=lambda value: value is None,
    )
    data: DemographicData = Field(description="Published or modeled demographic measurement.")
    source_ids: list[SourceId] = Field(min_length=1, description="Run-local sources for the audience measurement.")
    model: DemographicModel | None = Field(default=None, description="Reference and method when values were modeled.")

    @model_validator(mode="after")
    def _model_matches_data(self) -> Self:
        modeled = isinstance(self.data, DemographicDistribution) and any(g.state == "modeled" for g in self.data.groups)
        if modeled != (self.model is not None):
            raise ValueError("modeled values and their reference must travel together")
        if self.model and (self.model.reference.metric != self.data.metric or self.model.reference.coverage != "broader"):
            raise ValueError("model reference must measure the same metric for a broader population")
        return self

    def citations(self) -> set[SourceId]:
        """All sources needed to display or reproduce this observation."""
        return set(self.source_ids) | set(self.model.reference_source_ids if self.model else ())


def scorecard_demographics(observations: Sequence[DemographicObservation]) -> list[dict[str, object]]:
    """Only published numbers, with enough context for scorecard authoring to interpret them."""
    published: list[dict[str, object]] = []
    for observation in observations:
        if observation.model is None:
            published.append(observation.data.model_dump(mode="json", exclude_none=True))
        elif isinstance(observation.data, DemographicDistribution):
            data = observation.data.model_dump(mode="json", exclude_none=True)
            data["complete"] = False
            data["groups"] = [
                group.model_dump(mode="json", exclude_none=True)
                for group in observation.data.groups
                if group.state == "reported"
            ]
            published.append(data)
    return published
