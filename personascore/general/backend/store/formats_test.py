"""Content formats: what a format may be made of, the bounds on its size and nesting, and saving one in a project."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from personascore.conftest import WORKSPACE_ID
from personascore.general.backend.store import Store
from personascore.general.backend.store.formats import (
    MAX_FIELDS,
    MAX_LEVEL,
    ContentFormatDefinition,
    FormatField,
    Repeat,
    key_from,
)
from personascore.general.backend.store.store_testing import SCOPE, content_format, text_field
from personascore.ontology.backend.enums import FieldKind
from personascore.ontology.backend.scope import ProjectScope


def _field(**fields: Any) -> FormatField:
    return FormatField.model_validate({"key": "headline", "label": "Headline", "kind": "text"} | fields)


def _refused(match: str, **fields: Any) -> None:
    """Assert a field with these settings is refused with a message containing `match`."""
    with pytest.raises(ValidationError, match=match):
        _field(**fields)


@pytest.mark.unit
def test_a_text_field_keeps_its_limits_and_refuses_a_minimum_above_its_maximum():
    field = _field(min_length=10, max_length=60)
    assert (field.min_length, field.max_length, field.long) == (10, 60, False)
    _refused("at least as large", min_length=61, max_length=60)
    _refused("less than or equal", max_length=5001)


@pytest.mark.unit
def test_a_number_field_refuses_a_smallest_above_its_largest():
    assert _field(kind="number", minimum=0, maximum=99).maximum == 99
    _refused("at least as large", kind="number", minimum=10, maximum=9)


@pytest.mark.unit
def test_a_field_carries_only_the_settings_of_its_own_kind():
    """A setting left over from another kind would silently mean nothing, so it is refused, naming the field."""
    _refused("Headline: max_length cannot be set on a number field", kind="number", max_length=60)
    _refused("minimum cannot be set on a text field", minimum=1)
    _refused("choices cannot be set on a text field", choices=["a", "b"])
    _refused("fields cannot be set on a text field", fields=[text_field("inner")])
    _refused("whole cannot be set on a yes_no field", kind="yes_no", whole=False)
    # A default sent explicitly, as a form that lists every setting does, is not a stray setting.
    assert _field(kind="yes_no", whole=True, choices=[], max_length=None).kind == "yes_no"


@pytest.mark.unit
def test_a_choice_field_needs_at_least_two_distinct_choices():
    assert _field(kind="choice", choices=[" Monthly ", "Yearly"]).choices == ["Monthly", "Yearly"]
    _refused("at least two", kind="choice", choices=["Monthly"])
    _refused("more than once", kind="choice", choices=["Monthly", "monthly"])
    _refused("at least two", kind="choice")


@pytest.mark.unit
def test_a_group_holds_fields_with_distinct_keys_and_never_another_group():
    group = _field(kind="group", fields=[text_field("name"), text_field("pitch")])
    assert [f.key for f in group.fields] == ["name", "pitch"]
    _refused("at least one field", kind="group")
    _refused("more than once", kind="group", fields=[text_field("name"), text_field("name")])
    inner = _field(key="inner", kind="group", fields=[text_field("name")])
    _refused("cannot hold another group", kind="group", fields=[inner])


@pytest.mark.unit
def test_a_repeating_field_says_how_many_and_refuses_at_least_above_at_most():
    assert _field(repeat={"at_least": 3, "at_most": 6}).repeat == Repeat(at_least=3, at_most=6)
    with pytest.raises(ValidationError, match="at least as large"):
        Repeat(at_least=4, at_most=3)
    with pytest.raises(ValidationError):
        Repeat(at_least=1, at_most=16)


@pytest.mark.unit
def test_a_format_needs_distinct_top_level_keys_and_stays_within_its_field_budget():
    with pytest.raises(ValidationError, match="more than once"):
        content_format(fields=[text_field("headline"), text_field("headline")])
    with pytest.raises(ValidationError):
        content_format(fields=[])
    # Twelve groups of three: each level is within its own bound, the format as a whole is not.
    groups = [_field(key=f"g{n}", kind="group", fields=[text_field(f"f{i}") for i in range(3)]) for n in range(12)]
    assert sum(1 + len(g.fields) for g in groups) > MAX_FIELDS
    with pytest.raises(ValidationError, match=f"at most {MAX_FIELDS} fields"):
        content_format(fields=groups)


@pytest.mark.unit
def test_pricing_plans_fit_and_are_as_deep_as_a_format_goes():
    """The deepest shape allowed: a repeating group whose own field repeats."""
    features = text_field("features", repeat=Repeat(at_least=3, at_most=6))
    plans = _field(key="plans", kind="group", repeat={"at_least": 2, "at_most": 4}, fields=[text_field("name"), features])
    made = ContentFormatDefinition(name="Pricing plans", fields=[plans])
    assert made.fields[0].fields[1].repeat == Repeat(at_least=3, at_most=6)
    assert MAX_LEVEL == 2


@pytest.mark.unit
@pytest.mark.parametrize(
    ("label", "taken", "key"),
    [
        ("Headline", [], "headline"),
        ("  Button label!  ", [], "button_label"),
        ("Headline", ["headline"], "headline_2"),
        ("Headline", ["headline", "headline_2"], "headline_3"),
        ("3 reasons", [], "f_3_reasons"),
        ("???", [], "field"),
        ("Überschrift", [], "uberschrift"),
    ],
)
def test_a_key_is_made_from_the_name_and_is_unique_among_its_siblings(label: str, taken: list[str], key: str):
    assert key_from(label, taken) == key


@pytest.mark.unit
def test_a_field_kind_is_stored_as_its_plain_value():
    assert _field(kind=FieldKind.yes_no).model_dump()["kind"] == "yes_no"


@pytest.mark.record_store
@pytest.mark.component
async def test_a_saved_format_reads_back_whole_and_stays_inside_its_project(store: Store):
    features = text_field("features", repeat=Repeat(at_least=3, at_most=6))
    plans = _field(key="plans", kind="group", repeat={"at_least": 2, "at_most": 4}, fields=[text_field("name"), features])
    saved = await store.content_formats.insert(SCOPE, content_format("fmt_1", name="Pricing plans", fields=[plans]))
    assert await store.content_formats.get(SCOPE, "fmt_1") == saved
    elsewhere = ProjectScope(workspace_id=WORKSPACE_ID, project_id="proj_sibling")
    assert await store.content_formats.get(elsewhere, "fmt_1") is None
    assert await store.content_formats.list(elsewhere) == []


@pytest.mark.record_store
@pytest.mark.component
async def test_replacing_a_format_changes_its_content_and_nothing_else(store: Store):
    saved = await store.content_formats.insert(SCOPE, content_format("fmt_1"))
    changed = ContentFormatDefinition(
        name="Hero, shorter", description="The top of the page.", fields=[text_field("headline")]
    )
    replaced = await store.content_formats.replace(SCOPE, "fmt_1", changed)
    assert replaced is not None
    assert (replaced.name, [f.key for f in replaced.fields]) == ("Hero, shorter", ["headline"])
    assert (replaced.id, replaced.created_at, replaced.created_by) == (saved.id, saved.created_at, saved.created_by)
    assert await store.content_formats.replace(SCOPE, "fmt_missing", changed) is None
