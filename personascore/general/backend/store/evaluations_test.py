"""Evaluations: a result is either scored, with its repeats, or says why not; and a run's evaluations are found."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from personascore.general.backend.store import Store
from personascore.general.backend.store.store_testing import SCOPE, criterion_result, evaluation


@pytest.mark.unit
def test_a_scored_evaluation_reports_the_range_of_its_repeats():
    e = evaluation(sample_scores=[44.0, 52.5, 47.0], score=47.8)
    assert (e.low, e.high) == (44.0, 52.5)


@pytest.mark.unit
def test_an_evaluation_without_a_score_must_say_why():
    failed = evaluation(score=None, sample_scores=[], criterion_results=[], error="The grader's answers were incomplete.")
    assert (failed.low, failed.high) == (None, None)
    with pytest.raises(ValidationError, match="must say why"):
        evaluation(score=None, sample_scores=[], criterion_results=[])
    with pytest.raises(ValidationError, match="keeps its repeats"):
        evaluation(sample_scores=[])


@pytest.mark.unit
def test_a_criterion_s_score_lies_within_its_repeats_range_on_the_scale():
    assert criterion_result("proof", 50, low=40, high=65).high == 65
    with pytest.raises(ValidationError, match="between low and high"):
        criterion_result("proof", 50, low=55, high=60)
    off_scale: list[dict[str, int]] = [{"score": 101, "high": 101}, {"low": -1}, {"page": 0}]
    for fields in off_scale:
        with pytest.raises(ValidationError):
            criterion_result(**fields)


@pytest.mark.record_store
@pytest.mark.component
async def test_for_run_returns_only_that_run_s_evaluations(store: Store):
    await store.scorecard_evaluations.insert(SCOPE, evaluation("eval_1"))
    await store.scorecard_evaluations.insert(SCOPE, evaluation("eval_2", run_id="run_2"))
    assert [e.id for e in await store.scorecard_evaluations.for_run(SCOPE, "run_1")] == ["eval_1"]
    assert await store.scorecard_evaluations.for_run(SCOPE, "run_9") == []
