# pyright: strict
"""Verify psychographic figures against cited text, and choose the ones a persona keeps.

The model proposes each figure with verbatim quotes; code keeps it only when a page the provider cited states the
population, geography and year, pairs the trait with its value in one passage and, for a rating, gives the scale.
Nothing is estimated: a figure the page does not state is dropped, and the qualitative findings still stand.
"""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from personascore.ontology.backend.psychographics import (
    PsychographicDimension,
    PsychographicMeasure,
    PsychographicObservation,
)
from personascore.personas.backend import quoted
from personascore.personas.backend.grounding import CitedPage
from personascore.personas.backend.quoted import ReadEvidence, has_number, has_percent, normalized, quoted_from

MAX_LINES = 30
"""The most figure lines one answer may propose; later lines are ignored."""
MAX_PER_DIMENSION = 6
"""The most figures a persona keeps of each dimension, so one long table cannot crowd out the rest."""
PAGE_READS = 20
"""The most pages one run reads to check figures, which often rest on search results rather than citations."""
ROW_LENGTH = 120
"""The longest passage that may pair a value with its population alone, as one row of a table about the trait."""

PSYCHOGRAPHIC_INSTRUCTIONS = """
PSYCHOGRAPHIC_DATA: one compact JSON object per line, no markdown. Section "psychographics".
When the sections include "psychographics", always look up the O*NET work styles, work values and interests of the
nearest occupation, and search for surveys of the audience's attitudes and priorities (for example trust in AI or
automation, appetite for risk, scepticism of vendors, career goals). Write a line for each figure you find.
Output {"data": {...}, "quotes": ["verbatim source passages"]}. Each data object has dimension (work_style,
work_value, interest, attitude or priority), trait (worded exactly as published), kind ("rating" or "share"), value,
population and geography (verbatim), year (only when the source states it), optional denominator (published sample
size), and coverage ("target"
when the source covers the requested audience, "broader" when it covers a broader population).
- kind "rating": a score on the publisher's scale; add scale {"low", "high"} and quote the passage that states it.
- kind "share": the percentage of the population agreeing with a statement or naming a priority; no scale.
Quote the trait and its value together in one passage, or, on a page about one trait, the table row that pairs the
population with its value. Quote the population, geography and any year. Use only one
source per record and at most six records per dimension, the most important first. Omit what no source publishes and
never calculate or estimate a figure yourself.
"""


class Candidate(BaseModel):
    """A model extraction awaiting verification against its provider-placed citation."""

    model_config = ConfigDict(extra="forbid")

    data: PsychographicMeasure = Field(description="Candidate psychographic measurement.")
    quotes: list[str] = Field(min_length=1, max_length=20, description="Verbatim passages to check against the page.")


def candidates(lines: Sequence[str]) -> list[tuple[str, Candidate]]:
    """Parse each independent line so one malformed figure cannot discard the rest."""
    parsed: list[tuple[str, Candidate]] = []
    for line in lines[:MAX_LINES]:
        try:
            parsed.append((line, Candidate.model_validate_json(line)))
        except ValidationError:
            continue
    return parsed


def _states(text: str, data: PsychographicMeasure) -> bool:
    return has_percent(text, data.value) if data.kind == "share" else has_number(text, data.value)


def _pairs(quote: str, data: PsychographicMeasure, context: str) -> bool:
    """Whether one passage ties the value to this figure, once the words it is tied by are set aside.

    Either the passage names the trait beside its value, or, on a page about the trait (named in another quote), it
    is one short table row naming the population beside its value, as O*NET lists each occupation's rating.
    """
    trait, population = normalized(data.trait), normalized(data.population)
    if trait in quote:
        return _states(quote.replace(trait, " ", 1), data)
    return (
        trait in context
        and len(quote) <= ROW_LENGTH
        and population in quote
        and _states(quote.replace(population, " ", 1), data)
    )


def verified(candidate: Candidate, evidence: Sequence[str]) -> bool:
    """Every quote occurs on the cited page, and together they state the figure, its population and its scale."""
    data = candidate.data
    # The provider quotes its own view of a page, whose tables and spacing differ from the reader's text of it.
    if not quoted_from(candidate.quotes, evidence, loose=True):
        return False
    quotes = [normalized(quote) for quote in candidate.quotes]
    # Who, where and when may be quoted in separate passages, such as a table's caption and its header.
    context = " ".join(quotes)
    if not all(normalized(label) in context for label in (data.population, data.geography)):
        return False
    if not all(has_number(context, n) for n in (data.year, data.denominator) if n is not None):
        return False
    # The scale's ends must be quoted too: a 4 means little until the reader knows it is out of 5, not 7.
    if data.scale is not None and not (has_number(context, data.scale.low) and has_number(context, data.scale.high)):
        return False
    return any(_pairs(quote, data, context) for quote in quotes)


async def verify_pages(
    items: Sequence[tuple[Candidate, list[CitedPage]]],
    resolved: dict[str, str | None],
    read: ReadEvidence,
) -> list[tuple[Candidate, CitedPage]]:
    """Each attested candidate with the first page that attests it, reading pages only when excerpts fall short."""
    return await quoted.verify_pages(items, resolved, read, verified, limit=PAGE_READS)


def select_observations(observations: Sequence[PsychographicObservation]) -> list[PsychographicObservation]:
    """One figure per trait, the target population first and then the newest, and a few of each dimension."""
    selected: list[PsychographicObservation] = []
    for dimension in PsychographicDimension:
        best: dict[str, PsychographicObservation] = {}
        for row in observations:
            if row.data.dimension != dimension:
                continue
            # The first figure seen for a trait keeps its place; a better-ranked one replaces it there.
            key = normalized(row.data.trait)
            held = best.get(key)
            if held is None or _rank(row) > _rank(held):
                best[key] = row
        selected.extend(list(best.values())[:MAX_PER_DIMENSION])
    return selected


def _rank(row: PsychographicObservation) -> tuple[bool, int]:
    return row.data.coverage == "target", row.data.year or 0
