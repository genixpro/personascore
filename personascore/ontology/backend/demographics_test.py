"""Demographic records preserve published semantics and reject contradictory values."""

import pytest
from pydantic import ValidationError

from personascore.ontology.backend.demographics import (
    DemographicDistribution,
    DemographicForecast,
    DemographicGroup,
    DemographicInterval,
    DemographicObservation,
    DemographicStatistic,
    scorecard_demographics,
)

pytestmark = pytest.mark.unit

POPULATION = {"population": "Analysts", "geography": "Canada", "start_year": 2025, "coverage": "target"}
AGE = {"metric": "age", "kind": "bands", **POPULATION, "complete": False}
SEX = {"metric": "sex", "kind": "categories", **POPULATION, "complete": True}
PAY = {
    "metric": "pay",
    "kind": "statistic",
    **POPULATION,
    "value": 88_000,
    "unit": "currency",
    "statistic": "median",
    "currency": "CAD",
    "pay_period": "year",
}
FORECAST = {
    "metric": "employment_outlook",
    "kind": "forecast",
    **POPULATION,
    "base_year": 2025,
    "horizon_year": 2035,
    "unit": "percent_change",
    "value": 12,
}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"lower": 15}, "interval bounds"),
        ({"level": None}, "interval bounds"),
        ({"kind": "published_range"}, "interval bounds"),
    ],
)
def test_a_confidence_interval_needs_ordered_bounds_and_a_confidence_level(changes, message):
    with pytest.raises(ValidationError, match=message):
        DemographicInterval.model_validate({"lower": 8, "upper": 12, "kind": "confidence", "level": 90} | changes)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"state": "suppressed"}, "only reported"),
        ({"value": None}, "only reported"),
        ({"interval": {"lower": 12, "upper": 18, "kind": "published_range"}}, "within its interval"),
        ({"upper_age_or_size": 18}, "invalid inclusive band"),
        ({"state": "modeled"}, "require a model range"),
    ],
)
def test_group_state_value_range_and_band_agree(changes, message):
    with pytest.raises(ValidationError, match=message):
        DemographicGroup.model_validate({"label": "20-24", "value": 10, "lower_age_or_size": 20} | changes)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"kind": "bands"}, "does not match"),
        ({"metric": "pay"}, "does not match"),
        ({"end_year": 2024}, "invalid reporting period"),
        ({"groups": [{"label": "A", "value": 60}, {"label": "a", "value": 40}]}, "unique"),
        ({"groups": [{"label": "A", "value": 75}, {"label": "B", "value": 40}]}, "exceed 100%"),
        ({"groups": [{"label": "A", "value": 60, "lower_age_or_size": 21}]}, "cannot contain numeric bands"),
        ({"complete": False, "groups": [{"label": "A", "value": None, "state": "suppressed"}]}, "needs a reported share"),
    ],
)
def test_the_distribution_cannot_mix_shapes_bands_totals_or_reporting_periods(changes, message):
    with pytest.raises(ValidationError, match=message):
        DemographicDistribution.model_validate((SEX | {"groups": [{"label": "A", "value": 100}]}) | changes)


def test_complete_rounded_categories_keep_published_shares():
    data = DemographicDistribution.model_validate(
        SEX | {"groups": [{"label": label, "value": 33} for label in ("A", "B", "C")]}
    )
    obs = DemographicObservation(data=data, source_ids=["src_1"])
    assert [group.value for group in data.groups] == [33, 33, 33]
    assert scorecard_demographics([obs])[0]["groups"] == [group.model_dump(exclude_none=True) for group in data.groups]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"value": -1}, "nonnegative"),
        ({"pay_period": None}, "units must match"),
        ({"interval": {"lower": 90_000, "upper": 99_000, "kind": "published_range"}}, "within its published interval"),
        ({"interval": {"lower": -1, "upper": 99_000, "kind": "published_range"}}, "nonnegative"),
    ],
)
def test_pay_requires_a_currency_period_and_valid_nonnegative_value(changes, message):
    with pytest.raises(ValidationError, match=message):
        DemographicStatistic.model_validate(PAY | changes)


def test_published_pay_can_carry_a_range():
    data = DemographicStatistic.model_validate(
        PAY
        | {
            "interval": {"lower": 79_000, "upper": 99_000, "kind": "published_range"},
        }
    )
    assert data.interval and data.interval.lower == 79_000


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"horizon_year": 2025}, "invalid employment forecast"),
        ({"value": -101}, "invalid employment forecast"),
        ({"series": [{"year": 2024, "value": 7}]}, "ordered and within"),
        ({"series": [{"year": 2033, "value": 9}, {"year": 2030, "value": 5}]}, "ordered and within"),
        ({"series": [{"year": 2033, "value": -101}]}, "invalid employment change"),
    ],
)
def test_a_forecast_requires_an_ordered_series_inside_the_horizon(changes, message):
    with pytest.raises(ValidationError, match=message):
        DemographicForecast.model_validate(FORECAST | changes)


def test_a_modeled_age_distribution_requires_a_compatible_reference_and_its_citations():
    data = AGE | {
        "groups": [
            {
                "label": "40+",
                "value": 40,
                "lower_age_or_size": 40,
                "state": "modeled",
                "interval": {"lower": 0, "upper": 100, "kind": "model_range"},
            },
        ]
    }
    with pytest.raises(ValidationError, match="reference must travel together"):
        DemographicObservation.model_validate({"data": data, "source_ids": ["src_1"]})
    bad_reference = SEX | {"groups": [{"label": "A", "value": 100}], "coverage": "broader"}
    with pytest.raises(ValidationError, match="same metric"):
        DemographicObservation.model_validate(
            {
                "data": data,
                "source_ids": ["src_1"],
                "model": {"reference": bad_reference, "reference_source_ids": ["src_2"]},
            }
        )
