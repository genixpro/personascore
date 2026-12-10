"""A score's displayed agreement is determined by the spread of complete gradings."""

import pytest

from personascore.ontology.backend.measures import grading_agreement

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("sd", "level"), [(0, 5), (0.5, 5), (0.51, 4), (1.5, 4), (1.51, 3), (3, 3), (3.01, 2), (4.5, 2), (4.51, 1)]
)
def test_three_gradings_show_their_sample_deviation_and_band(sd: float, level: int):
    agreement = grading_agreement([50 - sd, 50, 50 + sd])
    assert agreement and agreement.samples == 3
    assert agreement.sd == pytest.approx(sd) and agreement.level == level


def test_no_agreement_without_two_gradings():
    assert grading_agreement([]) is None and grading_agreement([0]) is None
