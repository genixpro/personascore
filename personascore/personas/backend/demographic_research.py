# pyright: strict
"""Verify demographic measurements against cited text and derive bounded estimates."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import Awaitable, Callable, Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from personascore.ontology.backend.demographics import (
    DemographicData,
    DemographicDistribution,
    DemographicForecast,
    DemographicGroup,
    DemographicInterval,
    DemographicMetric,
    DemographicModel,
    DemographicObservation,
)
from personascore.ontology.backend.measures import ResearchConfidence
from personascore.personas.backend.grounding import CitedPage

ReadEvidence = Callable[[str], Awaitable[str]]
MAX_MEASUREMENTS = 24

DEMOGRAPHIC_INSTRUCTIONS = """
DEMOGRAPHIC_DATA: one compact JSON object per line, no markdown. Section "demographics".
Search published statistics for the occupation and audience, including age, sex, gender, education, seniority,
team_size, employer_industry, employer_size, pay, employment_count and employment_outlook.
Use occupation-specific data where possible and cite the primary table or page on each line.
Output {"data": {...}, "quotes": ["verbatim source passages including table rows and headers"]}.
Each data object has metric (one of the identifiers above), population and geography (verbatim), start_year,
optional end_year and denominator, and coverage ("target" when the source covers the requested audience,
"broader" when it covers a broader population). Here are the data shapes:
- kind "bands" (age, team_size, employer_size) or "categories" (sex, gender, education, seniority,
  employer_industry); include complete (boolean), precision (decimal places in published shares), and groups.
  Each group has label (verbatim), value (percentage points or null), state ("reported", "missing", or "suppressed").
  For bands include lower_age_or_size and upper_age_or_size (inclusive; null upper for an open-ended band).
- kind "statistic" for pay (unit "currency", statistic "mean" or "median", ISO currency and pay_period
  "hour", "week", "month" or "year") or employment_count (unit "people", statistic "count"). Include value.
- kind "forecast" for employment_outlook; include value (percent change), unit "percent_change", base_year,
  horizon_year, and optional series [{year, value}] of published percent changes relative to the same base.
- A group, value, or series point may carry interval {lower, upper, kind, level} when the publisher provides one.
  Use kind "confidence" with its published percentage level or "published_range" without a level.
For a broader reference distribution, optionally add proxy_confidence with level 1 to 5 and a short reason
explaining how well that reference represents the requested audience for estimating missing shares.
Keep source-defined categories, bands, precision, and suppressed cells. Quote the population, geography, years,
units and sample size when present. Quote the group label and share together, and the year and value together
for each series point. Use only one source per record. Omit unsupported metrics. Never calculate estimates yourself.
If the target has partial shares and a broader population has a full distribution with compatible definitions,
report them as separate records. Do not write DEMOGRAPHIC prose lines.
"""


class Candidate(BaseModel):
    """A model extraction awaiting verification against its provider-placed citation."""

    model_config = ConfigDict(extra="forbid")

    data: DemographicData = Field(description="Candidate demographic measurement.")
    proxy_confidence: ResearchConfidence | None = Field(
        description="Model assessment of this reference population as a proxy for the target audience.", default=None
    )
    quotes: list[str] = Field(min_length=1, max_length=140, description="Verbatim passages to check against the cited page.")


def candidates(lines: Sequence[str]) -> list[tuple[str, Candidate]]:
    """Parse each independent line so a malformed metric cannot discard the full response."""
    parsed: list[tuple[str, Candidate]] = []
    for line in lines[:MAX_MEASUREMENTS]:
        try:
            candidate = Candidate.model_validate_json(line)
        except ValidationError:
            continue
        if isinstance(candidate.data, DemographicDistribution) and any(g.state == "modeled" for g in candidate.data.groups):
            continue
        parsed.append((line, candidate))
    return parsed


def _normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\N{MINUS SIGN}", "-").casefold()
    return " ".join(text.split())


def _numbers(text: str) -> list[float]:
    clean = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return [float(match) for match in re.findall(r"(?<![\d.])-?\d+(?:\.\d+)?(?!\.\d|\d)", clean)]


def _has_number(text: str, value: float) -> bool:
    return value in _numbers(text)


def _has_percent(text: str, value: float) -> bool:
    matches = re.finditer(r"(-?\d+(?:\.\d+)?)\s*(?:%|percent\b)", text)
    return any(float(match[1]) == value for match in matches)


def _has_interval(text: str, uncertainty: DemographicInterval | None) -> bool:
    return uncertainty is None or (
        _has_number(text, uncertainty.lower)
        and _has_number(text, uncertainty.upper)
        and (uncertainty.level is None or _has_percent(text, uncertainty.level))
    )


def _verified_band(group: DemographicGroup) -> bool:
    low, high = group.lower_age_or_size, group.upper_age_or_size
    if low is None:
        return True
    label = _normalized(group.label).replace("\N{EN DASH}", "-").replace("\N{EM DASH}", "-")
    numbers = _numbers(label)
    if high is None or low == high:
        return numbers == [low]
    if re.search(r"\b(?:under|below|less than|younger than)\b|<", label):
        return low == 0 and numbers == [high + 1]
    return numbers == [low, high]


def _has_share(text: str, group: DemographicGroup, percent_header: bool) -> bool:
    if _normalized(group.label) not in text or not _verified_band(group):
        return False
    if group.state == "suppressed":
        return bool(re.search(r"\bsuppressed\b|(?:^|\s)\(?(?:s|d|\*+)\)?(?:\s|$)", text))
    # Remove the label before checking the numeric cell, so an age band cannot attest to its own percentage.
    cell = text.replace(_normalized(group.label), "", 1)
    if group.value is not None and _has_percent(cell, group.value):
        return _has_interval(cell, group.interval)
    # With a percent column header a bare value is safe only if the quoted cell contains a single number.
    return percent_header and _numbers(cell) == [group.value] and group.interval is None


def verified(candidate: Candidate, evidence: Sequence[str]) -> bool:
    """Each quote must occur on the cited page, and numeric fields need corresponding quoted evidence."""
    data = candidate.data
    quotes = [_normalized(quote) for quote in candidate.quotes]
    texts = [_normalized(text) for text in evidence]
    if any(len(quote) < 3 or not any(quote in text for text in texts) for quote in quotes):
        return False
    context = " ".join(quotes)
    if not all(_normalized(label) in context for label in (data.population, data.geography)):
        return False
    if not all(
        _has_number(context, number) for number in (data.start_year, data.end_year, data.denominator) if number is not None
    ):
        return False

    # Table rows establish shares; their header may supply the percentage unit.
    if isinstance(data, DemographicDistribution):
        header = any(re.fullmatch(r".*\b(?:percent|percentage)\b.*|%", quote) for quote in quotes)
        return all(g.state == "missing" or any(_has_share(quote, g, header) for quote in quotes) for g in data.groups)
    # Projection values must stay paired with their published dates and baseline.
    if isinstance(data, DemographicForecast):
        return (
            ("%" in context or "percent" in context)
            and all(_has_number(context, n) for n in (data.base_year, data.horizon_year))
            and any(_has_percent(q, data.value) and _has_interval(q, data.interval) for q in quotes)
            and _has_interval(context, data.interval)
            and all(
                any(
                    _has_number(q, point.year) and _has_number(q, point.value) and _has_interval(q, point.interval)
                    for q in quotes
                )
                for point in data.series
            )
        )
    # Counts use a jobs or employment label. Wages also need their period and currency.
    if data.unit == "people":
        return any(
            re.search(r"\b(?:employment|employed|jobs|workers)\b", q)
            and _has_number(q, data.value)
            and _has_interval(q, data.interval)
            for q in quotes
        )
    pay_period = {"hour": "hour", "week": "week", "month": "month", "year": "year|annual"}
    periodic = re.search(pay_period.get(data.pay_period or "", r"(?!)"), context)
    statistic = data.statistic in context or (data.statistic == "mean" and "average" in context)
    # A bare dollar sign cannot distinguish dollar-denominated currencies in general.
    currency_symbols = {"USD": "$", "CAD": "$", "GBP": "£", "EUR": "€", "JPY": "¥"}
    currency_supported = data.currency is None or (
        _normalized(data.currency) in context
        or (data.currency == "USD" and "$" in context and _normalized(data.geography) in {"united states", "u.s.", "us"})
        or (data.currency in {"EUR", "GBP", "JPY"} and currency_symbols[data.currency] in context)
    )
    return (
        currency_supported
        and periodic is not None
        and statistic
        and any(
            _has_number(quote, data.value)
            and _has_interval(quote, data.interval)
            and any(word in quote for word in ("median", "mean", "average", "employment", "employed", "jobs"))
            for quote in quotes
        )
    )


async def verify_pages(
    items: Sequence[tuple[Candidate, list[CitedPage]]],
    resolved: dict[str, str | None],
    read: ReadEvidence,
) -> list[tuple[Candidate, CitedPage]]:
    """Use the provider's extracts first, requesting at most twelve cited public pages per run."""
    hits: dict[int, CitedPage] = {}
    needs_page: dict[int, list[tuple[str, CitedPage]]] = {}
    for index, (candidate, pages) in enumerate(items):
        for page in pages:
            url = resolved.get(page.url)
            if not url:
                continue
            # Provider excerpts must attest to the full record before they can replace a page read.
            if verified(candidate, page.excerpts):
                hits[index] = page
                break
            needs_page.setdefault(index, []).append((url, page))

    # Do not read pages on the network when the provider already returned sufficient source text.
    pending = [(index, pages) for index, pages in needs_page.items() if index not in hits]
    urls = list(dict.fromkeys(url for _, pages in pending for url, _ in pages))[:12]
    cache = dict(zip(urls, await asyncio.gather(*(read(url) for url in urls)), strict=True))
    # Keep the first attesting citation only, so competing pages cannot jointly verify a value.
    for index, pages in pending:
        candidate = items[index][0]
        for url, page in pages:
            if verified(candidate, [cache.get(url, "")]):
                hits[index] = page
                break
    return [(items[index][0], page) for index, page in sorted(hits.items())]


def _group_key(group: DemographicGroup) -> tuple[str, int | None, int | None]:
    return _normalized(group.label), group.lower_age_or_size, group.upper_age_or_size


def modeled_from(target: DemographicObservation, proxy: DemographicObservation) -> DemographicObservation | None:
    """Allocate the unreported audience share in proportion to matching broader categories."""
    direct, reference = target.data, proxy.data
    if not isinstance(direct, DemographicDistribution) or not isinstance(reference, DemographicDistribution):
        return None
    if (
        direct.metric != reference.metric
        or direct.complete
        or direct.coverage != "target"
        or reference.coverage != "broader"
        or not reference.complete
        or (direct.start_year, direct.end_year, _normalized(direct.geography))
        != (reference.start_year, reference.end_year, _normalized(reference.geography))
        or any(group.state == "suppressed" for group in direct.groups)
    ):
        return None
    # Keep target shares and use the reference only for the unallocated remainder.
    known = {_group_key(group): group for group in direct.groups if group.value is not None}
    known_keys = {_group_key(group) for group in direct.groups}
    proxy_keys = {_group_key(group) for group in reference.groups}
    if not known or not known_keys <= proxy_keys or len(known) >= len(proxy_keys):
        return None
    remaining = 100 - sum(group.value or 0 for group in known.values())
    unknown = [group for group in reference.groups if _group_key(group) not in known]
    weight = sum(group.value or 0 for group in unknown)
    if remaining <= 0 or not weight:
        return None
    # Feasible extremes allocate none or all of the residual to an unknown category.
    groups = [
        known[_group_key(group)]
        if _group_key(group) in known
        else group.model_copy(
            update={
                "value": (group.value or 0) / weight * remaining,
                "state": "modeled",
                "interval": DemographicInterval(
                    lower=0 if len(unknown) > 1 else remaining, upper=remaining, kind="model_range"
                ),
            }
        )
        for group in reference.groups
    ]
    # Revalidate generated values and bands before persisting them.
    data = DemographicDistribution.model_validate(
        {
            **direct.model_dump(),
            "groups": [group.model_dump() for group in groups],
            "complete": True,
        }
    )
    return DemographicObservation(
        data=data,
        source_ids=target.source_ids,
        model=DemographicModel(
            confidence=proxy.proxy_confidence, reference=reference, reference_source_ids=proxy.source_ids
        ),
    )


def select_observations(observations: Sequence[DemographicObservation]) -> list[DemographicObservation]:
    """Prefer complete direct evidence, then compatible estimates, partial direct evidence, and broader evidence."""
    selected: list[DemographicObservation] = []
    for metric in DemographicMetric:
        rows = sorted(
            (row for row in observations if row.data.metric == metric),
            key=lambda row: (row.data.end_year or row.data.start_year, row.data.start_year),
            reverse=True,
        )
        # Complete direct measurements take priority regardless of proxy recency.
        target = [row for row in rows if row.data.coverage == "target"]
        proxies = [row for row in rows if row.data.coverage == "broader"]
        complete = next(
            (row for row in target if not isinstance(row.data, DemographicDistribution) or row.data.complete), None
        )
        if complete is not None:
            selected.append(complete)
        elif target:
            # An estimate needs matching source inputs. The partial observation is still useful on its own.
            estimate = next(
                (modeled for row in target for proxy in proxies if (modeled := modeled_from(row, proxy)) is not None),
                None,
            )
            selected.append(estimate or target[0])
        elif proxies:
            selected.append(proxies[0])
    return selected
