"""Structured measurements need evidence, and estimates may only fill compatible unknown shares."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from personascore.ontology.backend.demographics import (
    DemographicDistribution,
    DemographicGroup,
    DemographicMetric,
    DemographicObservation,
    scorecard_demographics,
)
from personascore.ontology.backend.enums import ResearchModule
from personascore.personas.backend.demographic_research import (
    Candidate,
    candidates,
    modeled_from,
    select_observations,
    verified,
    verify_pages,
)
from personascore.personas.backend.grounding import CitedPage
from personascore.personas.backend.research import QuickResearch, read_answer, write_up
from personascore.personas.backend.research_testing import lines_of, provider_response

PAGE = "https://statistics.example/analysts"
META = "Analysts in the United States, 2025, sample size 200"
QUOTES = [META, "18-29 25%", "30-49 50%", "50+ 25%"]
GROUPS = [
    DemographicGroup(label="18-29", value=25, lower_age_or_size=18, upper_age_or_size=29),
    DemographicGroup(label="30-49", value=50, lower_age_or_size=30, upper_age_or_size=49),
    DemographicGroup(label="50+", value=25, lower_age_or_size=50),
]


def distribution(*, broader: bool = False, partial: bool = False, suppressed: bool = False) -> DemographicDistribution:
    groups = (
        GROUPS
        if not partial
        else [
            GROUPS[0],
            GROUPS[1].model_copy(update={"value": None, "state": "suppressed" if suppressed else "missing"}),
        ]
    )
    return DemographicDistribution(
        metric=DemographicMetric.age,
        coverage="broader" if broader else "target",
        kind="bands",
        population="Workers" if broader else "Analysts",
        geography="United States",
        start_year=2025,
        denominator=200,
        complete=not partial,
        groups=groups,
    )


@pytest.mark.unit
def test_complete_bands_validate_totals_order_and_missingness():
    data = distribution().model_dump()
    with pytest.raises(ValidationError, match="ordered and disjoint"):
        DemographicDistribution.model_validate({**data, "groups": list(reversed(data["groups"]))})
    with pytest.raises(ValidationError, match="complete distributions"):
        DemographicDistribution.model_validate({**data, "groups": data["groups"][:-1]})
    zero = DemographicGroup(label="50+", value=0, lower_age_or_size=50)
    assert zero.state == "reported" and zero.value == 0


@pytest.mark.unit
def test_model_allocates_remaining_share_and_exposes_the_identification_range():
    target = DemographicObservation(data=distribution(partial=True), source_ids=["src_1"])
    reference = DemographicObservation(data=distribution(broader=True), source_ids=["src_2"])
    estimate = modeled_from(target, reference)
    assert estimate and isinstance(estimate.data, DemographicDistribution)
    assert estimate.citations() == {"src_1", "src_2"}
    assert [group.value for group in estimate.data.groups] == [25, 50, 25]
    assert [group.state for group in estimate.data.groups] == ["reported", "modeled", "modeled"]
    range_ = estimate.data.groups[1].interval
    assert range_ and (range_.lower, range_.upper, range_.level) == (0, 75, None)
    assert scorecard_demographics([estimate])[0]["groups"] == [GROUPS[0].model_dump(exclude_none=True)]
    assert (
        modeled_from(target, reference.model_copy(update={"data": reference.data.model_copy(update={"start_year": 2024})}))
        is None
    )
    assert (
        modeled_from(
            DemographicObservation(data=distribution(partial=True, suppressed=True), source_ids=["src_1"]),
            reference,
        )
        is None
    )


@pytest.mark.unit
def test_quotes_must_support_the_share_and_be_present_on_the_publisher_page():
    candidate = Candidate(data=distribution(), quotes=QUOTES)
    assert verified(candidate, ["\n".join(QUOTES)])
    assert not verified(candidate, ["\n".join(QUOTES).replace("50+ 25%", "50+ 24%")])
    assert not verified(candidate.model_copy(update={"quotes": [META, "18-29", *QUOTES[2:]]}), QUOTES)


@pytest.mark.component
async def test_write_up_accepts_attributed_data_and_drops_unverified_and_legacy_lines():
    trusted = Candidate(data=distribution(), quotes=QUOTES).model_dump_json()
    invented = Candidate(data=distribution(), quotes=[*QUOTES, "Invented quote"]).model_dump_json()
    output = QuickResearch(
        role_summary="Analyze systems.", demographics=["Most have a degree."], demographic_data=[invented, trusted]
    )
    response = provider_response(output, {trusted: [PAGE], invented: [PAGE]})
    called: list[str] = []

    async def read(url: str) -> str:
        called.append(url)
        return "\n".join(QUOTES)

    result = await write_up(
        read_answer(lines_of(output)),
        [response],
        research_modules=[ResearchModule.role, ResearchModule.demographics],
        read_evidence=read,
    )
    assert called == [PAGE]
    assert result.claims == []
    assert result.demographics == [DemographicObservation(data=distribution(), source_ids=["src_1"])]
    assert [source.url for source in result.sources] == [PAGE]


@pytest.mark.unit
def test_paid_figures_and_outlook_use_the_published_units_and_years():
    pay_quote = "Median annual pay for Analysts in the United States in 2025 was $88,000."
    pay = Candidate.model_validate(
        {
            "data": {
                "metric": "pay",
                "kind": "statistic",
                "population": "Analysts",
                "geography": "United States",
                "start_year": 2025,
                "coverage": "target",
                "unit": "currency",
                "statistic": "median",
                "currency": "USD",
                "pay_period": "year",
                "value": 88_000,
            },
            "quotes": [pay_quote],
        }
    )
    assert verified(pay, [pay_quote])
    assert not verified(pay.model_copy(update={"data": pay.data.model_copy(update={"pay_period": "week"})}), [pay_quote])

    forecast_quote = "Analysts, United States. Employment change from 2025 to 2035 is projected at 12%."
    forecast = Candidate.model_validate(
        {
            "data": {
                "metric": "employment_outlook",
                "kind": "forecast",
                "population": "Analysts",
                "geography": "United States",
                "start_year": 2025,
                "coverage": "target",
                "unit": "percent_change",
                "base_year": 2025,
                "horizon_year": 2035,
                "value": 12,
                "series": [{"year": 2030, "value": 7}],
            },
            "quotes": [forecast_quote, "2030: 7% projected change"],
        }
    )
    assert verified(forecast, [forecast_quote, "2030: 7% projected change"])
    assert not verified(forecast, [forecast_quote])


@pytest.mark.unit
def test_selection_keeps_partial_data_when_no_valid_estimate_or_complete_publishable_record_exists():
    partial = DemographicObservation(data=distribution(partial=True, suppressed=True), source_ids=["src_1"])
    complete = DemographicObservation(data=distribution(), source_ids=["src_2"])
    proxy = DemographicObservation(data=distribution(broader=True), source_ids=["src_3"])
    assert select_observations([proxy, partial, complete]) == [complete]
    assert select_observations([proxy, partial]) == [partial]
    assert select_observations([proxy]) == [proxy]


@pytest.mark.unit
def test_the_parser_keeps_cited_extractions_and_ignores_bad_lines_and_model_invented_estimates():
    candidate = Candidate(data=distribution(), quotes=QUOTES)
    record = candidate.model_dump(mode="json")
    record["data"]["groups"][0].update(
        {
            "state": "modeled",
            "interval": {"lower": 0, "upper": 100, "kind": "model_range"},
        }
    )
    entry = candidate.model_dump_json()
    assert candidates(["invalid JSON", json.dumps(record), entry]) == [(entry, candidate)]


@pytest.mark.unit
def test_published_category_rows_and_open_age_bands_require_matching_metadata_and_suppression():
    data = {
        "metric": "age",
        "kind": "bands",
        "population": "Analysts",
        "geography": "United States",
        "start_year": 2025,
        "coverage": "target",
        "complete": False,
        "denominator": 200,
        "groups": [
            {"label": "Under 25", "lower_age_or_size": 0, "upper_age_or_size": 24, "value": 20},
            {"label": "25+", "lower_age_or_size": 25, "value": None, "state": "suppressed"},
        ],
    }
    quotes = [META, "Under 25 20%", "25+ suppressed"]
    candidate = Candidate.model_validate({"data": data, "quotes": quotes})
    assert verified(candidate, quotes)
    assert not verified(
        candidate.model_copy(update={"data": candidate.data.model_copy(update={"geography": "Canada"})}), quotes
    )
    assert not verified(
        candidate.model_copy(update={"data": candidate.data.model_copy(update={"denominator": 300})}), quotes
    )

    categorical_quotes = [META, "Percent of total", "Male 60", "Female 40"]
    categorical = Candidate.model_validate(
        {
            "data": {
                **data,
                "metric": "sex",
                "kind": "categories",
                "complete": True,
                "groups": [{"label": "Male", "value": 60}, {"label": "Female", "value": 40}],
            },
            "quotes": categorical_quotes,
        }
    )
    assert verified(categorical, categorical_quotes)


@pytest.mark.unit
async def test_an_unresolved_citation_never_triggers_a_page_read():
    candidate = Candidate(data=distribution(), quotes=QUOTES)

    async def read(url: str) -> str:
        pytest.fail(f"should not open {url}")

    assert await verify_pages([(candidate, [CitedPage(PAGE)])], {PAGE: None}, read) == []


@pytest.mark.unit
def test_model_requires_matching_bands_with_positive_reference_weight():
    target = DemographicObservation(data=distribution(partial=True), source_ids=["src_1"])
    reference = distribution(broader=True)
    incompatible = reference.model_copy(
        update={
            "groups": [GROUPS[0], GROUPS[1].model_copy(update={"label": "30-49 years"}), GROUPS[2]],
        }
    )
    zero_weight = reference.model_copy(
        update={
            "groups": [group.model_copy(update={"value": value}) for group, value in zip(GROUPS, [100, 0, 0], strict=True)],
        }
    )
    for proxy in (incompatible, zero_weight):
        assert modeled_from(target, DemographicObservation(data=proxy, source_ids=["src_2"])) is None
    estimate = select_observations([target, DemographicObservation(data=reference, source_ids=["src_2"])])[0]
    assert estimate.model is not None
