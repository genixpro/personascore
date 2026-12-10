# pyright: strict
"""Estimate a Judge's price on the same reference rubric used to value Standard."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field

from personascore.general.backend.llm.calls import LlmCall
from personascore.general.backend.llm.judges import JudgeConfiguration

Amount = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
BOOK = Path(__file__).with_name("judge_price_book.json")


class TokenRate(BaseModel):
    """USD per million tokens for the reference workload's pricing tier."""

    input: Amount = Field(description="USD per million uncached input tokens.")
    output: Amount = Field(description="USD per million billed output tokens, including reasoning.")
    cache_read: Amount = Field(description="USD per million cached tokens read.")
    cache_write: Amount = Field(description="USD per million tokens written to cache.")
    source: str = Field(description="Provider and rate source for this reference workload.")


class TokenProfile(BaseModel):
    """Measured request overhead and output from one model and reasoning level."""

    requests: int = Field(gt=0, description="Number of measured requests.")
    input_per_request: Amount = Field(description="Mean uncached input tokens per reference request.")
    cache_read_per_request: Amount = Field(default=Decimal(0), description="Mean cache-read tokens per reference request.")
    cache_write_per_request: Amount = Field(default=Decimal(0), description="Mean cache-write tokens per reference request.")
    output_per_criterion: Amount = Field(description="Mean total billed output per criterion.")
    reasoning_per_request: Amount | None = Field(
        default=None, description="Mean measured reasoning tokens, if reported separately."
    )
    measured_at: str | None = Field(default=None, description="UTC time of the latest observation.")


class PriceBook(BaseModel):
    """Provider rates and measured token demand published together."""

    criteria: int = Field(gt=0, description="Number of criteria in the representative rubric.")
    visible_per_criterion: Amount = Field(description="Mean visible output tokens per criterion.")
    rates: dict[str, TokenRate] = Field(description="Per-model provider rates.")
    profiles: dict[str, dict[str, TokenProfile]] = Field(
        description="Measured usage by model and effective reasoning level."
    )
    rubric_input_per_criterion: dict[str, Amount] = Field(
        default_factory=dict, description="Additional prompt tokens for each criterion sharing a request, by model."
    )
    fixture: str = Field(default="landing-page-v1", description="Versioned reference evidence and rubric.")

    def cost(self, config: JudgeConfiguration) -> Decimal:
        """Estimate USD for all slots, including the final partial criterion group."""
        calls = (self.criteria + config.criteria_per_call - 1) // config.criteria_per_call
        total = Decimal(0)
        for entry in config.models:
            try:
                rate = self.rates[entry.model]
                profile = self.profiles[entry.model][entry.effort]
            except KeyError as exc:
                raise ValueError(f"Benchmark {entry.model} at {entry.effort} effort before pricing it.") from exc
            inputs = (
                profile.input_per_request * rate.input
                + profile.cache_read_per_request * rate.cache_read
                + profile.cache_write_per_request * rate.cache_write
            )
            # Providers include hidden reasoning in billed output, even when its separate count is unavailable.
            output = profile.output_per_criterion * self.criteria
            if profile.reasoning_per_request is not None:
                output = self.visible_per_criterion * self.criteria + profile.reasoning_per_request * calls
            extra_input = self.rubric_input_per_criterion.get(entry.model, Decimal(0)) * (self.criteria - calls)
            total += entry.repeats * (inputs * calls + extra_input * rate.input + output * rate.output)
        return total / 1_000_000

    def milliscores(self, config: JudgeConfiguration, standard: JudgeConfiguration) -> int:
        """Round the published per-card ratio once, to thousandths of a score."""
        baseline = self.cost(standard)
        if baseline <= 0:
            raise ValueError("Standard needs a positive measured cost before pricing Judges.")
        return max(1, int((1000 * self.cost(config) / baseline).to_integral_value(rounding=ROUND_HALF_UP)))


def measure(rows: Sequence[LlmCall]) -> TokenProfile:
    """Average disjoint usage counters over successfully metered grading requests."""
    if not rows or any(row.criteria_count is None or row.output_tokens is None or row.input_tokens is None for row in rows):
        raise ValueError("Measurements require complete grading usage.")
    count = len(rows)
    criteria = sum(row.criteria_count or 0 for row in rows)
    return TokenProfile(
        requests=count,
        input_per_request=Decimal(sum(row.input_tokens or 0 for row in rows)) / count,
        cache_read_per_request=Decimal(sum(row.cache_read_input_tokens or 0 for row in rows)) / count,
        cache_write_per_request=Decimal(sum(row.cache_write_input_tokens or 0 for row in rows)) / count,
        output_per_criterion=Decimal(sum(row.output_tokens or 0 for row in rows)) / criteria,
        reasoning_per_request=(
            Decimal(sum(row.reasoning_tokens or 0 for row in rows)) / count
            if all(row.reasoning_tokens is not None for row in rows)
            else None
        ),
        measured_at=max(row.created_at for row in rows).isoformat(),
    )


def repository_book() -> PriceBook:
    """Load the fallback measurements shipped with this installation."""
    return PriceBook.model_validate_json(BOOK.read_bytes())
