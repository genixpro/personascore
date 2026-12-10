"""Ready-made formats: each is a usable format, with limits that match what its platform publishes."""

from __future__ import annotations

import pytest

from personascore.general.backend.store.formats import ContentFormatDefinition, FormatField
from personascore.improvements.backend.content import check_content
from personascore.improvements.backend.templates import TEMPLATES, LimitSource, template

pytestmark = pytest.mark.unit


def _limits(template_id: str) -> dict[str, int | None]:
    found = template(template_id)
    assert found is not None
    return {f.label: f.max_length for f in found.fields}


def test_templates_have_distinct_ids_and_names_and_plain_text_comes_first():
    """Plain text is the simplest format, so it is the first one offered."""
    assert len({t.id for t in TEMPLATES}) == len({t.name for t in TEMPLATES}) == len(TEMPLATES)
    assert TEMPLATES[0].id == "plain_text"
    assert template("no_such") is None


@pytest.mark.parametrize("ready", TEMPLATES, ids=[t.id for t in TEMPLATES])
def test_a_template_is_a_format_a_founder_could_have_built(ready: ContentFormatDefinition):
    """Every field has a key and instructions, and the whole passes the same checks as a saved format."""
    again = ContentFormatDefinition.model_validate(ready.model_dump(include={"name", "description", "fields"}))

    def every(fields: list[FormatField]) -> list[FormatField]:
        return [g for f in fields for g in (f, *every(f.fields))]

    assert all(f.key and f.instructions for f in every(again.fields))


@pytest.mark.parametrize("ready", TEMPLATES, ids=[t.id for t in TEMPLATES])
def test_a_template_says_where_its_limits_come_from(ready):
    assert (ready.limits == LimitSource.none) == (ready.limits_note == "")


def test_platform_limits_are_the_published_ones():
    """Google Ads Help, Apple's product page reference and X's character counting, read on 2026-12-09."""
    assert _limits("google_search_ad") == {"Headlines": 30, "Descriptions": 90}
    assert _limits("app_store") == {"Name": 30, "Subtitle": 30, "Promotional text": 170}
    assert _limits("x_post") == {"Post": 280}
    ad = template("google_search_ad")
    assert ad is not None
    assert [(f.repeat.at_least, f.repeat.at_most) for f in ad.fields if f.repeat] == [(3, 15), (2, 4)]


def test_the_pricing_template_takes_real_pricing():
    pricing = template("pricing")
    assert pricing is not None
    plan = {
        "name": "Starter",
        "monthly_price": 0,
        "who_it_is_for": "One shop trying it out.",
        "features": ["3 dashboards", "Email support", "CSV export"],
        "button_label": "Start free",
    }
    content, problems = check_content(pricing.fields, {"plans": [plan, plan | {"name": "Team", "monthly_price": 49}]})
    assert problems == []
    assert content["plans"][1]["monthly_price"] == 49  # type: ignore[index]
