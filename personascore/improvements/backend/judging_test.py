"""Judging content: what the judge is told, what code accepts of its answer, and when a grading is given up on."""

from __future__ import annotations

import pytest
from pydantic_ai.messages import UserPromptPart

from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.llm.llm_testing import decimal_fields, replying, unreachable
from personascore.general.backend.store.formats import ContentFormatDefinition
from personascore.general.backend.store.store_testing import content_format, criterion, scorecard
from personascore.improvements.backend.judging import (
    Answer,
    Subject,
    Verdict,
    VerdictRejectedError,
    check_verdict,
    judge,
    prompt_for,
)

pytestmark = pytest.mark.unit

CARD = scorecard(criteria=[criterion("relevance", 3), criterion("proof", 1)], description="Does the hero earn a read?")
FORMAT = ContentFormatDefinition.model_validate(content_format().model_dump())
SUBJECT = Subject(
    format=FORMAT,
    goal="Make a head of product read on.",
    content={"headline": "Dashboards your shop will read", "subheadline": "Set up in an afternoon."},
)


def _verdict(relevance: int = 80, proof: int = 40) -> Verdict:
    return Verdict(
        answers=[
            Answer(criterion="proof", score=proof, evidence="No customer is named.", improvement="Name one result."),
            Answer(criterion="relevance", score=relevance, evidence="It says shop.", improvement="Name the role."),
        ]
    )


async def _judge(llm):
    return await judge(llm, SUBJECT, CARD, check=1, model="test-model", effort="medium")


def test_the_judge_is_asked_for_whole_numbers_only():
    assert decimal_fields(Verdict) == []


def test_a_verdict_must_answer_each_question_exactly_once():
    check_verdict(CARD, _verdict())
    with pytest.raises(VerdictRejectedError, match="expected one answer"):
        check_verdict(CARD, Verdict(answers=_verdict().answers[:1]))
    with pytest.raises(VerdictRejectedError):
        check_verdict(CARD, Verdict(answers=[*_verdict().answers, _verdict().answers[0]]))


def test_the_judge_reads_the_scorecard_and_the_content_under_its_fields_names_and_never_the_weights():
    prompt = prompt_for(SUBJECT, CARD)
    assert '"Headline": "Dashboards your shop will read"' in prompt
    assert '"kind_of_content": "Hero section"' in prompt and "Make a head of product read on." in prompt
    # The card stands alone: its name, what it is for and its questions, worded as a page's grader is given them.
    assert prompt.startswith('Scorecard: "First impression"') and "Does the hero earn a read?" in prompt
    assert "Is there relevance?" in prompt and "weight" not in prompt


async def test_a_grading_totals_by_the_card_s_weights_and_keeps_the_notes_in_the_card_s_order():
    llm, seen = replying(_verdict())
    made = await _judge(llm)
    assert made is not None
    assert (made.score, made.scorecard_revision_id, made.check) == (70.0, "card_1", 1)
    assert [(q.criterion_id, q.score, q.criterion_title) for q in made.criterion_results] == [
        ("relevance", 80, "Is there relevance?"),
        ("proof", 40, "Is there proof?"),
    ]
    sent = [p.content for p in seen[0][-1].parts if isinstance(p, UserPromptPart)]
    assert "The content:" in str(sent[0])


async def test_an_unusable_answer_is_asked_for_once_more_and_then_given_up_on():
    partial = Verdict(answers=_verdict().answers[:1])
    llm, seen = replying(partial, _verdict(60, 60))
    made = await _judge(llm)
    assert made is not None and made.score == 60.0
    assert len(seen) == 2
    llm, seen = replying(partial, partial)
    assert await _judge(llm) is None
    assert len(seen) == 2


async def test_an_outage_is_not_swallowed_as_an_unusable_answer():
    with pytest.raises(ModelUnavailable):
        await _judge(unreachable())
