"""Psychographic measures describe the population in a role, on the scale or as the share the publisher used."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from personascore.ontology.backend.psychographics import (
    PsychographicDimension,
    PsychographicMeasure,
    PsychographicObservation,
    PsychographicScale,
    scorecard_psychographics,
)

pytestmark = pytest.mark.unit


def rating(**changes: object) -> PsychographicMeasure:
    fields: dict[str, object] = {
        "dimension": PsychographicDimension.work_style,
        "trait": "Attention to Detail",
        "kind": "rating",
        "value": 92,
        "scale": PsychographicScale(low=0, high=100),
        "population": "Accountants and Auditors",
        "geography": "United States",
        "year": 2025,
        "coverage": "target",
    }
    return PsychographicMeasure.model_validate({**fields, **changes})


def test_a_rating_lies_on_the_scale_the_publisher_used():
    assert rating().value == 92
    with pytest.raises(ValidationError, match="on its scale"):
        rating(value=120)
    with pytest.raises(ValidationError, match="needs the publisher's scale"):
        rating(scale=None)
    with pytest.raises(ValidationError, match="low end"):
        PsychographicScale(low=5, high=1)


def test_a_share_is_a_percentage_of_the_population_and_carries_no_scale():
    share = rating(dimension=PsychographicDimension.attitude, trait="Trust AI output", kind="share", value=41, scale=None)
    assert share.value == 41
    with pytest.raises(ValidationError, match="percentage"):
        rating(kind="share", scale=None, value=140)
    with pytest.raises(ValidationError, match="carries no scale"):
        rating(kind="share", value=40)


def test_an_observation_cites_at_least_one_source():
    with pytest.raises(ValidationError):
        PsychographicObservation(data=rating(), source_ids=[])
    assert PsychographicObservation(data=rating(), source_ids=["src_1"]).citations() == {"src_1"}


def test_scorecard_authoring_reads_each_measure_with_its_population_and_scale():
    (measure,) = scorecard_psychographics([PsychographicObservation(data=rating(), source_ids=["src_1"])])
    assert measure["trait"] == "Attention to Detail"
    assert measure["scale"] == {"low": 0, "high": 100}
    assert measure["population"] == "Accountants and Auditors"
    assert "source_ids" not in measure
