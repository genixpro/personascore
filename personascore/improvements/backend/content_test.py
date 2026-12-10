"""Checking content against its format: what is kept, what is tidied, and each way a version can break a format."""

from __future__ import annotations

import json
from typing import Any

import pytest

from personascore.general.backend.store.formats import FormatField, Repeat
from personascore.general.backend.store.store_testing import text_field
from personascore.improvements.backend.content import answer_schema, check_content, labelled, limits_of

pytestmark = pytest.mark.unit


def _field(key: str, kind: str, **fields: Any) -> FormatField:
    return FormatField.model_validate({"key": key, "label": key.replace("_", " ").capitalize(), "kind": kind} | fields)


HERO = [text_field("headline", min_length=10, max_length=30), text_field("subheadline", long=True, max_length=80)]
PLANS = [
    _field(
        "plans",
        "group",
        repeat={"at_least": 2, "at_most": 3},
        fields=[
            text_field("name", max_length=20),
            _field("price", "number", minimum=0, maximum=999),
            _field("billed", "choice", choices=["Monthly", "Yearly"]),
            _field("popular", "yes_no"),
            text_field("features", repeat=Repeat(at_least=2, at_most=3), max_length=40),
        ],
    )
]


def _plan(**fields: Any) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "name": "Starter",
        "price": 29,
        "billed": "Monthly",
        "popular": False,
        "features": ["Unlimited dashboards", "Email support"],
    }
    return plan | fields


def _problems(fields: list[FormatField], value: object) -> list[str]:
    return check_content(fields, value)[1]


def test_content_that_fits_is_kept_with_its_text_tidied_and_stray_fields_dropped():
    given = {"headline": "  Ship twice\n as fast ", "subheadline": "Line one.\n\nLine two.  ", "extra": "ignored"}
    content, problems = check_content(HERO, given)
    assert problems == []
    # One-line text is put on one line; long text keeps its paragraphs. Both lose their outer spaces.
    assert content == {"headline": "Ship twice as fast", "subheadline": "Line one.\n\nLine two."}


def test_text_outside_its_limits_is_named_with_its_length_and_the_limit():
    assert _problems(HERO, {"headline": "Too short", "subheadline": "Fine."}) == [
        "Headline is 9 characters; the fewest is 10."
    ]
    assert _problems(HERO, {"headline": "x" * 31, "subheadline": "y" * 81}) == [
        "Headline is 31 characters; the most is 30.",
        "Subheadline is 81 characters; the most is 80.",
    ]


def test_a_missing_empty_or_wrongly_typed_answer_is_a_problem():
    assert _problems(HERO, {"headline": "Ship twice as fast"}) == ["Subheadline is missing."]
    assert _problems([text_field("note")], {"note": "   "}) == ["Note is empty."]
    assert _problems([text_field("note")], {"note": 7}) == ["Note must be text."]
    assert _problems(HERO, ["not", "an", "object"]) == ["The content must be a set of named fields."]
    # A text field that explicitly allows no characters may be left empty.
    assert check_content([text_field("note", min_length=0)], {"note": ""}) == ({"note": ""}, [])


def test_characters_are_counted_as_a_person_would_count_them():
    """A limit is in characters, not bytes: an accented letter or an emoji is one."""
    field = [text_field("headline", max_length=5)]
    assert _problems(field, {"headline": "Zoë 🚀"}) == []
    assert _problems(field, {"headline": "Zoë 🚀!"}) == ["Headline is 6 characters; the most is 5."]


def test_a_web_or_email_address_must_look_like_one():
    web = [text_field("link", text_format="url")]
    assert _problems(web, {"link": "https://acme.example/pricing"}) == []
    assert _problems(web, {"link": "acme.example"}) == ["Link must be a web address starting with http:// or https://."]
    mail = [text_field("contact", text_format="email")]
    assert _problems(mail, {"contact": "sales@acme.example"}) == []
    assert _problems(mail, {"contact": "sales at acme"}) == ["Contact must be an email address."]


def test_nested_content_is_checked_all_the_way_down_and_problems_say_where():
    content, problems = check_content(PLANS, {"plans": [_plan(), _plan(name="Team", price="79", billed="yearly")]})
    assert problems == []
    # A number written as text is read as the number, and a choice is stored as the format spells it.
    assert (content["plans"][1]["price"], content["plans"][1]["billed"]) == (79, "Yearly")  # type: ignore[index]
    broken = {
        "plans": [
            _plan(price=1000, billed="Weekly", popular="yes"),
            _plan(name="x" * 21, features=["Only one"], price=9.5),
        ]
    }
    assert _problems(PLANS, broken) == [
        "Plans 1, Price is 1000; the largest is 999.",
        "Plans 1, Billed must be one of: Monthly, Yearly.",
        "Plans 1, Popular must be yes or no.",
        "Plans 2, Name is 21 characters; the most is 20.",
        "Plans 2, Price must be a whole number.",
        "Plans 2, Features has 1; the fewest is 2.",
    ]


def test_a_repeating_field_takes_a_list_within_its_counts():
    assert _problems(PLANS, {"plans": [_plan()]}) == ["Plans has 1; the fewest is 2."]
    assert _problems(PLANS, {"plans": [_plan()] * 4}) == ["Plans has 4; the most is 3."]
    assert _problems(PLANS, {"plans": _plan()}) == ["Plans must be a list."]


def test_a_number_may_be_a_decimal_only_when_the_field_allows_it():
    price = [_field("price", "number", whole=False, minimum=0)]
    assert check_content(price, {"price": "9.99"}) == ({"price": 9.99}, [])
    assert check_content(price, {"price": 29.0}) == ({"price": 29}, [])
    assert _problems(price, {"price": -1}) == ["Price is -1; the smallest is 0."]
    assert _problems(price, {"price": "about ten"}) == ["Price must be a number."]
    assert _problems(price, {"price": True}) == ["Price must be a number."]
    assert _problems(price, {"price": float("inf")}) == ["Price must be a number."]


def test_the_answer_schema_asks_for_every_field_and_never_for_a_decimal():
    """Gemini once wrote a decimal's digits until its answer ran out of tokens, so a decimal is asked for as text."""
    schema: Any = answer_schema([*PLANS, _field("discount", "number", whole=False)])
    assert schema["required"] == ["plans", "discount"]
    assert schema["properties"]["discount"]["type"] == "string"
    plans = schema["properties"]["plans"]
    assert (plans["type"], plans["minItems"], plans["maxItems"]) == ("array", 2, 3)
    plan = plans["items"]
    assert plan["required"] == ["name", "price", "billed", "popular", "features"]
    assert plan["properties"]["price"] == {"type": "integer", "description": "Price. From 0 to 999. A whole number."}
    assert plan["properties"]["billed"]["enum"] == ["Monthly", "Yearly"]
    assert plan["properties"]["popular"]["type"] == "boolean"
    assert "At most 20 characters" in plan["properties"]["name"]["description"]
    assert '"number"' not in json.dumps(schema)


def test_a_field_s_limits_read_as_a_sentence_a_founder_or_a_model_can_follow():
    assert limits_of(text_field("headline", min_length=10, max_length=30)) == "From 10 to 30 characters, on one line."
    assert limits_of(text_field("body", long=True)) == ""
    assert limits_of(text_field("link", text_format="url")) == "A web address, on one line."
    assert limits_of(_field("seats", "number", minimum=1)) == "1 or more. A whole number."
    assert limits_of(_field("billed", "choice", choices=["Monthly", "Yearly"])) == "One of: Monthly, Yearly."


def test_content_is_shown_to_a_judge_under_the_names_the_founder_gave_its_fields():
    content, _ = check_content(PLANS, {"plans": [_plan(), _plan(name="Team")]})
    shown = labelled(PLANS, content)
    assert list(shown) == ["Plans"]
    assert shown["Plans"][1] == {  # type: ignore[index]
        "Name": "Team",
        "Price": 29,
        "Billed": "Monthly",
        "Popular": False,
        "Features": ["Unlimited dashboards", "Email support"],
    }
