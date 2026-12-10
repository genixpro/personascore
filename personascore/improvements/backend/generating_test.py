"""Writing candidates: what the generator is asked and told, and what code keeps of its answer."""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic_ai.messages import UserPromptPart

from personascore.general.backend.llm.llm_testing import replying
from personascore.general.backend.store.formats import ContentFormatDefinition
from personascore.general.backend.store.store_testing import content_format
from personascore.improvements.backend.generating import Earlier, candidates_schema, kept, prompt_for, same, write

pytestmark = pytest.mark.unit

FORMAT = ContentFormatDefinition.model_validate(content_format().model_dump())


def _candidate(headline: str, idea: str = "Leads with speed") -> dict[str, Any]:
    return {"idea": idea, "content": {"headline": headline, "subheadline": "Set up in an afternoon."}}


def _answer(*candidates: dict[str, Any]) -> str:
    return json.dumps({"candidates": list(candidates)})


async def _write(llm, count: int = 2, seen: set[str] | None = None, earlier=()):
    return await write(
        llm,
        FORMAT,
        goal="Earn a read.",
        brief="Dashboards for shops.",
        count=count,
        earlier=earlier,
        seen=seen if seen is not None else set(),
        model="test-model",
        effort="medium",
    )


def test_the_answer_shape_asks_for_exactly_the_number_of_candidates_wanted():
    schema = candidates_schema(FORMAT.fields, 4)
    listed = schema["properties"]["candidates"]  # type: ignore[index]
    assert (listed["minItems"], listed["maxItems"]) == (4, 4)  # type: ignore[index]
    assert listed["items"]["required"] == ["idea", "content"]  # type: ignore[index]
    assert listed["items"]["properties"]["content"]["required"] == ["headline", "subheadline"]  # type: ignore[index]


def test_the_generator_is_told_the_format_s_rules_in_words_and_the_product_s_brief():
    prompt = prompt_for(FORMAT, goal="Earn a read.", brief="Dashboards for shops.", count=3)
    assert prompt.startswith("Write 3 candidates.")
    assert '"key": "headline"' in prompt and "At most 60 characters, on one line." in prompt
    assert "Dashboards for shops." in prompt and "Earn a read." in prompt
    assert "best_candidates_so_far" not in prompt and "dropped" not in prompt


def test_later_rounds_show_the_best_so_far_with_scores_and_what_judges_said():
    shown = Earlier(content={"headline": "Old", "subheadline": "Older."}, score=71.5, said=["Name the role."])
    prompt = prompt_for(
        FORMAT, goal="", brief="", count=2, earlier=[shown], rejected=["Headline is 72 characters; the most is 60."]
    )
    assert '"score_out_of_100": 71.5' in prompt and "Name the role." in prompt
    assert "Headline is 72 characters; the most is 60." in prompt
    assert '"the_product": "not stated"' in prompt


def test_only_candidates_that_fit_the_format_and_are_new_are_kept():
    seen = {same({"headline": "Already written", "subheadline": "Set up in an afternoon."})}
    answer = {
        "candidates": [
            _candidate("  Dashboards your shop\nwill read ", "  Leads with\n the reader "),
            _candidate("x" * 61),
            _candidate("ALREADY WRITTEN"),
            {"idea": "No content at all"},
            _candidate("Dashboards your shop will read"),
            "not a candidate",
        ]
    }
    written, wrong = kept(FORMAT.fields, answer, seen)
    assert [(w.idea, w.content["headline"]) for w in written] == [
        ("Leads with the reader", "Dashboards your shop will read")
    ]
    assert wrong == [
        "Headline is 61 characters; the most is 60.",
        "It repeated an earlier candidate.",
        "The content must be a set of named fields.",
        "It repeated an earlier candidate.",
        "The content must be a set of named fields.",
    ]
    assert kept(FORMAT.fields, "nonsense", set()) == ([], [])


async def test_a_shortfall_is_asked_for_once_more_with_what_was_wrong():
    llm, seen = replying(_answer(_candidate("First one"), _candidate("y" * 61)), _answer(_candidate("Second one")))
    written = await _write(llm, 2)
    assert [w.content["headline"] for w in written] == ["First one", "Second one"]
    again = str(next(p.content for p in seen[1][-1].parts if isinstance(p, UserPromptPart)))
    assert again.startswith("Write 1 candidate.\n") and "Headline is 61 characters; the most is 60." in again


async def test_no_more_than_were_asked_for_are_kept_and_a_full_answer_needs_no_second_request():
    llm, seen = replying(_answer(_candidate("One"), _candidate("Two"), _candidate("Three")))
    written = await _write(llm, 2)
    assert [w.content["headline"] for w in written] == ["One", "Two"]
    assert len(seen) == 1


async def test_a_generator_that_never_fits_the_format_yields_nothing_after_two_requests():
    llm, seen = replying(_answer(_candidate("z" * 61)), "this is not JSON")
    assert await _write(llm, 2) == []
    assert len(seen) == 2
