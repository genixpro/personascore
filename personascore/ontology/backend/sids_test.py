"""Check that names are readable, route safe and distinct from storage IDs."""

import pytest

from personascore.ontology.backend.sids import SidKind, make_slug, parse_sid

pytestmark = pytest.mark.unit


def test_slug_reserves_route_words_and_leaves_room_for_collisions():
    """Common screen names can still be used as display names."""
    assert make_slug(SidKind.persona, "  Côté & Product! ") == "cote-product"
    assert make_slug(SidKind.persona, "New") == "new-persona"
    assert make_slug(SidKind.persona, "☃") == "persona"
    assert len(make_slug(SidKind.persona, "a" * 100, 12)) == 64


def test_only_scorecard_sids_accept_a_revision():
    """A revision belongs to a rubric, and IDs never add path segments."""
    assert parse_sid("scorecard:landing-page@12", SidKind.scorecard) == ("landing-page", 12)
    assert parse_sid("persona:founder@12", SidKind.persona) is None
    assert parse_sid("persona:foo/bar", SidKind.persona) is None
    assert parse_sid("persona:foo%2Fbar", SidKind.persona) is None
    assert parse_sid("evidence:founder", SidKind.persona) is None
