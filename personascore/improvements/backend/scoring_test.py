"""An AI improvement's arithmetic: totals by question weight, scores by judge weight and scorecard, ranges and ranking."""

from __future__ import annotations

import pytest

from personascore.general.backend.store.improvements import PinnedScorecardRevision
from personascore.general.backend.store.store_testing import criterion, grading, scorecard, version
from personascore.improvements.backend.scoring import beyond_noise, check_score, ranked, summary, total_of

pytestmark = pytest.mark.unit

BUYERS = PinnedScorecardRevision(scorecard_revision_id="card_1", name="Buyers")
COLD = PinnedScorecardRevision(scorecard_revision_id="card_2", name="Cold visitor")


def test_a_grading_s_total_weighs_each_question_by_the_card_s_weights():
    card = scorecard(criteria=[criterion("relevance", 3), criterion("proof", 1)])
    assert total_of(card, {"relevance": 80, "proof": 40}) == 70.0


def test_a_check_s_score_counts_its_scorecards_equally():
    gradings = [grading(80), grading(50, scorecard_revision_id="card_2")]
    assert check_score([BUYERS], gradings) == 80.0
    assert check_score([BUYERS, COLD], gradings) == 65.0


def test_a_scorecard_with_no_usable_grading_leaves_the_version_unscored():
    """A version must not rank higher because the card that would have marked it down fell silent."""
    assert check_score([BUYERS, COLD], [grading(80)]) is None
    assert check_score([BUYERS], []) is None


def test_a_version_s_score_is_the_mean_of_its_checks_and_its_range_their_spread():
    assert summary([]) is None
    assert summary([72.0]) == (72.0, 72.0, 72.0)
    assert summary([72.0, 65.0]) == (68.5, 65.0, 72.0)


def test_versions_rank_best_first_with_the_earlier_winning_a_tie_and_the_unscored_left_out():
    a, b, c, d = (
        version("ver_a", score=60),
        version("ver_b", score=75),
        version("ver_c", score=75),
        version("ver_d"),
    )
    assert [x.id for x in ranked([a, b, c, d])] == ["ver_b", "ver_c", "ver_a"]


def test_two_versions_differ_beyond_noise_only_when_their_ranges_do_not_overlap():
    best = version("ver_a", score=80, low=76, high=84)
    close = version("ver_b", score=74, low=70, high=78)
    far = version("ver_c", score=60, low=58, high=62)
    assert beyond_noise(best, far) and beyond_noise(far, best)
    assert not beyond_noise(best, close)
    assert not beyond_noise(best, version("ver_d"))
