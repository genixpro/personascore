"""Tests of the tag registry and selection expressions (`testtags.py`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pscore.core import testtags
from pscore.core.errors import UsageError
from pscore.core.testtags import BinOp, Name, Not

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[6]


def registry(**extra_tags: dict[str, object]) -> testtags.Registry:
    """A small registry: two levels, two needs, one cost, `external` excluded by default."""
    tags: dict[str, object] = {
        "unit": {"dimension": "level", "description": "u"},
        "integration": {"dimension": "level", "description": "i"},
        "record_store": {"dimension": "needs", "description": "m"},
        "external": {"dimension": "needs", "description": "e", "excluded_by_default": True},
        "slow": {"dimension": "cost", "description": "s"},
        **extra_tags,
    }
    return testtags.parse(
        {
            "dimensions": {
                "level": {"rule": "exactly-one"},
                "needs": {"rule": "any"},
                "cost": {"rule": "at-most-one"},
            },
            "tags": tags,
        }
    )


def test_the_committed_registry_loads_and_defines_every_dimension_the_docs_name() -> None:
    """test-tags.toml at the repository root is valid and has the four dimensions of CONTRIBUTING.md."""
    reg = testtags.load(REPO_ROOT)
    assert set(reg.dimensions) == {"level", "needs", "kind", "cost"}, f"dimensions in test-tags.toml: {reg.dimensions}"
    assert reg.dimensions["level"] == "exactly-one", "every test has exactly one level"
    assert "external" in reg.excluded_by_default(), "tests reaching real services are excluded unless asked for"
    assert {"edit", "commit", "wide"} <= set(reg.profiles), f"the run policy's profiles: {sorted(reg.profiles)}"


def test_a_tag_in_an_undefined_dimension_is_rejected() -> None:
    """A tag must belong to a dimension the registry defines, so the lint can apply that dimension's rule."""
    with pytest.raises(ValueError, match="dimension 'speed'"):
        registry(fast={"dimension": "speed", "description": "f"})


def test_a_tag_name_must_work_as_a_pytest_marker() -> None:
    """Hyphens are invalid in `pytest.mark.<name>`, so a name like sample-data is refused when the registry is read."""
    with pytest.raises(ValueError, match="lower-case identifier"):
        registry(**{"sample-data": {"dimension": "needs", "description": "x"}})


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("unit", Name("unit")),
        ("not slow", Not(Name("slow"))),
        ("!slow", Not(Name("slow"))),
        ("unit and not record_store", BinOp("and", Name("unit"), Not(Name("record_store")))),
        ("unit && !record_store", BinOp("and", Name("unit"), Not(Name("record_store")))),
        # `and` binds tighter than `or`, as in both pytest -m and Vitest --tags-filter.
        ("unit or integration and slow", BinOp("or", Name("unit"), BinOp("and", Name("integration"), Name("slow")))),
        ("(unit || integration) && slow", BinOp("and", BinOp("or", Name("unit"), Name("integration")), Name("slow"))),
    ],
)
def test_expressions_accept_words_and_symbols_with_the_runners_precedence(text: str, expected: testtags.Expr) -> None:
    """Both spellings parse to the same tree, with not > and > or."""
    assert testtags.parse_expr(text) == expected, f"parse of {text!r}"


@pytest.mark.parametrize("text", ["", "unit and", "(unit", "unit record_store", "unit & record_store", "unit)"])
def test_a_malformed_expression_is_a_usage_error(text: str) -> None:
    """A typo in --tags stops with exit 2 and a message, rather than selecting something unexpected."""
    with pytest.raises(UsageError):
        testtags.parse_expr(text)


def test_an_unknown_tag_is_a_usage_error_listing_the_valid_ones() -> None:
    """`--tags nonsense` fails and the message lists every tag, so the fix is on screen."""
    with pytest.raises(UsageError, match=r"unknown tag\(s\) nonsense.*integration, record_store"):
        testtags.check_names(testtags.parse_expr("unit and nonsense"), registry())


def test_both_renderings_select_the_same_tests_as_the_parsed_expression() -> None:
    """to_pytest and to_vitest parenthesise every operation, so precedence survives translation exactly."""
    expr = testtags.parse_expr("not unit or record_store and not slow")
    assert testtags.to_pytest(expr) == "(not unit or (record_store and not slow))", "pytest -m rendering"
    assert testtags.to_vitest(expr) == "(!unit || (record_store && !slow))", "vitest --tags-filter rendering"


def test_combine_excludes_tags_excluded_by_default_unless_named() -> None:
    """`external` stays out of every selection except one that names it."""
    reg = registry()
    rendered = {
        text: testtags.to_pytest(expr) if (expr := testtags.combine(parts, reg)) else None
        for text, parts in {"unit": ["unit"], "external": ["external"], "nothing": []}.items()
    }
    assert rendered == {
        "unit": "(unit and not external)",
        "external": "external",
        "nothing": "not external",
    }, "external is excluded unless named, even when no --tags is given"


def test_combine_ands_the_profile_with_the_command_line() -> None:
    """A profile's tags and --tags both apply: the command line narrows a profile, never widens it."""
    combined = testtags.combine(["not slow", "record_store"], registry())
    assert combined is not None
    assert testtags.evaluate(combined, {"record_store"}), "a fast record_store test is selected"
    assert not testtags.evaluate(combined, {"record_store", "slow"}), "the profile's `not slow` still applies"


@pytest.mark.parametrize(
    ("text", "record_store_possible"),
    [
        ("unit", True),
        ("not record_store", False),
        ("unit and not record_store", False),
        ("not (record_store or slow)", False),
        ("record_store or not record_store", True),
        ("not slow", True),
    ],
)
def test_can_select_tells_whether_a_selection_could_include_a_tag(text: str, record_store_possible: bool) -> None:
    """MongoDB is started only when some record_store test could be selected."""
    assert testtags.can_select(testtags.parse_expr(text), "record_store") is record_store_possible, (
        f"{text!r} can select record_store"
    )
