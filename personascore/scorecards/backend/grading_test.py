"""Grading: what the grader is told, how its answer is checked, and how repeats become scores and ranges.

The model is a double that gives scripted grades in turn (llm_testing.py); nothing here reaches a real model.
"""

from __future__ import annotations

import pytest
from pydantic_ai import BinaryContent
from pydantic_ai.messages import ModelRequest, UserPromptPart

from personascore.general.backend.config import Settings
from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.llm.llm_testing import decimal_fields, replying, unreachable
from personascore.general.backend.store.store_testing import criterion, scorecard
from personascore.scorecards.backend.grading import (
    Finding,
    Grade,
    GradeRejectedError,
    GradingFailedError,
    check_grade,
    grade,
    is_noisy,
    prompt_for,
    summarise,
    weighted_total,
)

# relevance counts three times as much as proof.
CARD = scorecard(criteria=[criterion("relevance", 3), criterion("proof", 1)])
PDF = b"%PDF-1.7 fake"
SETTINGS = Settings(grade_repeats=2, grading_criteria_per_call=len(CARD.criteria))


def _grade(relevance: int, proof: int, *, page: int = 1, note: str = "") -> Grade:
    return Grade(
        findings=[
            Finding(
                criterion="relevance", score=relevance, page=page, evidence=f"Names the role.{note}", improvement="Say who."
            ),
            Finding(criterion="proof", score=proof, page=page, evidence=f"Logos only.{note}", improvement="Add a result."),
        ]
    )


@pytest.mark.unit
def test_the_grader_is_asked_for_whole_number_scores():
    """A decimal score could run on until the answer is cut off, as a proposed weight once did; code takes the means."""
    assert decimal_fields(Grade) == []


@pytest.mark.unit
def test_a_grade_must_answer_each_criterion_exactly_once():
    check_grade(CARD, _grade(50, 50), pages=3)
    one = Grade(findings=_grade(50, 50).findings[:1])
    twice = Grade(findings=[*_grade(50, 50).findings, _grade(50, 50).findings[0]])
    stranger = Grade(
        findings=[_grade(50, 50).findings[0], Finding(criterion="price", score=1, page=1, evidence="x", improvement="y")]
    )
    for bad in (one, twice, stranger):
        with pytest.raises(GradeRejectedError, match="one finding for each"):
            check_grade(CARD, bad, pages=3)


@pytest.mark.unit
def test_a_grade_may_only_cite_pages_the_capture_has():
    check_grade(CARD, _grade(50, 50, page=3), pages=3)
    with pytest.raises(GradeRejectedError, match=r"pages \[4\] are cited but the capture has 3"):
        check_grade(CARD, _grade(50, 50, page=4), pages=3)


@pytest.mark.unit
def test_the_total_is_the_scores_averaged_by_the_card_s_weights():
    # (80*3 + 40*1) / 4
    assert weighted_total(CARD, _grade(80, 40)) == 70.0


@pytest.mark.unit
def test_repeats_become_a_mean_and_a_range_per_criterion_and_a_total_each():
    results, totals = summarise(
        CARD, [_grade(60, 40, note=" (first)"), _grade(80, 40, page=2, note=" (second)"), _grade(72, 46)]
    )
    relevance, proof = results
    assert (relevance.score, relevance.low, relevance.high) == (70.7, 60.0, 80.0)
    assert (proof.score, proof.low, proof.high) == (42.0, 40.0, 46.0)
    assert proof.agreement is not None
    assert proof.agreement.samples == 3
    assert proof.agreement.sd == pytest.approx(12**0.5)
    assert proof.agreement.level == 2
    assert summarise(CARD, [_grade(60, 40)])[0][0].agreement is None
    assert totals == [55.0, 70.0, 65.5]
    # The words come from the repeat nearest the mean: 72 for relevance, and the earliest 40 for proof.
    assert (relevance.evidence, relevance.page) == ("Names the role.", 1)
    assert proof.evidence == "Logos only. (first)"
    assert (relevance.weight, relevance.criterion_title) == (3, "Is there relevance?")


@pytest.mark.unit
def test_repeats_are_noisy_when_one_criterion_spreads_past_fifteen_points():
    assert not is_noisy(CARD, [_grade(50, 50), _grade(65, 50)])
    assert is_noisy(CARD, [_grade(50, 50), _grade(66, 50)])


@pytest.mark.unit
def test_the_grader_uses_the_saved_rubric_as_its_only_scoring_context():
    """Source references cannot affect a saved scorecard's grading prompt."""
    card = CARD.model_copy(update={"description": "Measure buying readiness."})
    prompt = prompt_for(card)
    assert "Measure buying readiness." in prompt
    assert "relevance" in prompt and "proof" in prompt and "anchors" in prompt
    assert prompt_for(card.model_copy(update={"source": None})) == prompt


@pytest.mark.unit
async def test_each_repeat_is_one_call_that_carries_the_capture():
    llm, seen = replying(_grade(60, 40), _grade(70, 40))
    results, totals = await grade(llm, SETTINGS, CARD, pdf=PDF, pages=3)
    assert sorted(totals) == [55.0, 62.5]
    assert [r.score for r in results] == [65.0, 40.0]
    assert len(seen) == 2, "two repeats, two calls"
    for messages in seen:
        request = messages[-1]
        assert isinstance(request, ModelRequest)
        (part,) = [p for p in request.parts if isinstance(p, UserPromptPart)]
        assert isinstance(part.content, list)
        text, pdf = part.content
        assert isinstance(text, str) and "Criteria" in text
        assert isinstance(pdf, BinaryContent) and pdf.data == PDF and pdf.media_type == "application/pdf"


@pytest.mark.unit
async def test_a_noisy_pair_gets_a_third_repeat():
    llm, seen = replying(_grade(40, 40), _grade(70, 40), _grade(58, 40))
    results, totals = await grade(llm, SETTINGS, CARD, pdf=PDF, pages=3)
    assert len(seen) == 3
    assert len(totals) == 3
    assert (results[0].low, results[0].high) == (40.0, 70.0)


@pytest.mark.unit
async def test_an_unusable_answer_is_asked_again():
    # The first answer cites a page the capture does not have; it is dropped and the repeat re-asked.
    llm, seen = replying(_grade(50, 50, page=9), _grade(60, 40), _grade(62, 40))
    _, totals = await grade(llm, SETTINGS, CARD, pdf=PDF, pages=3)
    assert len(seen) == 3
    assert sorted(totals) == [55.0, 56.5]


@pytest.mark.unit
async def test_grading_fails_with_a_message_for_the_user_when_no_answer_is_usable():
    llm, seen = replying(*[_grade(50, 50, page=9)] * 4)
    with pytest.raises(GradingFailedError, match="could not be used"):
        await grade(llm, SETTINGS, CARD, pdf=PDF, pages=3)
    assert len(seen) == 4, "two repeats and both spare attempts, then it stops"


@pytest.mark.unit
async def test_one_usable_grade_out_of_two_still_scores():
    llm, _ = replying(_grade(60, 40), *[_grade(50, 50, page=9)] * 3)
    results, totals = await grade(llm, SETTINGS, CARD, pdf=PDF, pages=3)
    assert totals == [55.0]
    assert (results[0].low, results[0].high) == (60.0, 60.0)


@pytest.mark.unit
async def test_an_outage_is_not_retried_as_a_bad_answer():
    with pytest.raises(ModelUnavailable):
        await grade(unreachable(), SETTINGS, CARD, pdf=PDF, pages=3)


@pytest.mark.unit
async def test_direct_panel_gives_each_model_three_pdf_reads_and_averages_all_nine():
    """The same capture and rubric reach each judge three times, even when the judges disagree."""
    from personascore.general.backend.config import STANDARD_PANEL

    llm, seen = replying(*[_grade(score, score) for score in [10, 20, 30, 40, 50, 60, 70, 80, 90]])
    settings = SETTINGS.model_copy(update={"model_analysis": STANDARD_PANEL})
    results, totals = await grade(llm, settings, CARD, pdf=PDF, pages=3)
    assert len(seen) == len(totals) == 9
    assert [r.score for r in results] == [50, 50]
    for messages in seen:
        assert any(
            isinstance(p, BinaryContent) and p.data == PDF
            for part in messages[-1].parts
            if isinstance(part, UserPromptPart) and isinstance(part.content, list)
            for p in part.content
        )


@pytest.mark.unit
async def test_eight_valid_scores_cannot_replace_one_permanently_invalid_slot():
    """A scorecard requires three valid samples from every provider even after the retry budget is exhausted."""
    from personascore.general.backend.config import STANDARD_PANEL

    invalid = _grade(50, 50, page=9)
    llm, seen = replying(*[_grade(60, 60)] * 8, invalid, invalid, invalid)
    with pytest.raises(GradingFailedError, match=r"gemini-3\.1-flash-lite"):
        await grade(llm, SETTINGS.model_copy(update={"model_analysis": STANDARD_PANEL}), CARD, pdf=PDF, pages=1)
    assert len(seen) == 11


@pytest.mark.unit
@pytest.mark.parametrize("size", [1, 2])
async def test_grading_groups_only_the_requested_criteria_and_preserves_the_weighted_grade(size: int):
    card = CARD.model_copy(update={"criteria": [*CARD.criteria, criterion("price", 1)]})
    findings = [
        *_grade(80, 40).findings,
        Finding(criterion="price", score=60, page=1, evidence="Price is shown.", improvement="Give the unit."),
    ]
    groups = [findings[start : start + size] for start in range(0, len(findings), size)]
    llm, seen = replying(*(Grade(findings=group) for group in groups))
    settings = Settings(grade_repeats=1) if size == 1 else Settings(grade_repeats=1, grading_criteria_per_call=size)
    results, totals = await grade(llm, settings, card, pdf=PDF, pages=3)
    assert [r.score for r in results] == [80, 40, 60]
    assert totals == [68.0]
    for messages, group in zip(seen, groups, strict=True):
        request = messages[-1]
        assert isinstance(request, ModelRequest)
        (part,) = [p for p in request.parts if isinstance(p, UserPromptPart)]
        assert isinstance(part.content, list)
        assert isinstance(part.content[0], BinaryContent) and part.content[0].data == PDF
        prompt = next(p for p in part.content if isinstance(p, str))
        assert {f.criterion for f in findings if f'"{f.criterion}"' in prompt} == {f.criterion for f in group}


@pytest.mark.unit
async def test_judge_configuration_controls_the_model_slots_and_criteria_per_call():
    from personascore.general.backend.llm.judges import JudgeConfiguration, JudgeModel

    config = JudgeConfiguration(
        models=(
            JudgeModel(model="gpt-6-luna", effort="medium", repeats=1),
            JudgeModel(model="claude-haiku-5-5", effort="high", repeats=2),
        ),
        criteria_per_call=2,
    )
    llm, seen = replying(*[_grade(60, 40)] * 3)
    results, totals = await grade(llm, Settings(), CARD, pdf=PDF, pages=3, judge=config)
    assert totals == [55.0] * 3
    assert len(seen) == 3
    assert [result.score for result in results] == [60, 40]


@pytest.mark.unit
async def test_grading_usage_records_group_size_effort_and_delivery():
    from personascore.general.backend.llm.calls import LlmCall

    recorded: list[LlmCall] = []
    llm, _ = replying(_grade(60, 40), _grade(60, 40))

    async def collect(row: LlmCall) -> None:
        recorded.append(row)

    llm.record_call = collect
    await grade(llm, SETTINGS, CARD, pdf=PDF, pages=3)
    assert [(row.criteria_count, row.effort, row.delivery) for row in recorded] == [(2, "medium", "online")] * 2


@pytest.mark.unit
async def test_historical_single_openai_grading_keeps_its_effective_medium_reasoning():
    from personascore.general.backend.llm.calls import LlmCall

    llm, _ = replying(_grade(60, 40), _grade(60, 40))
    recorded: list[LlmCall] = []

    async def collect(row: LlmCall) -> None:
        recorded.append(row)

    llm.record_call = collect
    settings = SETTINGS.model_copy(update={"model_analysis": "gpt-6-luna", "effort_analysis": "high"})
    await grade(llm, settings, CARD, pdf=PDF, pages=3)
    assert [row.effort for row in recorded] == ["medium", "medium"]
