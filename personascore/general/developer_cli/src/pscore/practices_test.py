"""The design and evaluation commands detect missing screen references and weaker evidence."""

import pytest

from pscore import practices

pytestmark = pytest.mark.unit


def test_new_screen_needs_each_theme_and_width(tmp_path):
    """Every navigable screen has four independently reviewable references."""
    folder = tmp_path / "personascore/demo/frontend"
    folder.mkdir(parents=True)
    (folder / "screens.ts").write_text('{ id: "demo", path: "/demo" }')
    assert len(practices.missing_references(tmp_path)) == 4


def _screens(tmp_path, *ids):
    folder = tmp_path / "personascore/demo/frontend"
    folder.mkdir(parents=True)
    (folder / "screens.ts").write_text("".join(f'{{ id: "{i}", path: "/{i}" }}' for i in ids))


def _references(tmp_path, *names):
    folder = tmp_path / "docs/ui-snapshots"
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        for theme in ("light", "dark"):
            for width in (390, 1440):
                (folder / f"{name}-{theme}-{width}.png").write_bytes(b"")


def test_a_screen_may_add_reviewed_scenes_of_its_tabs(tmp_path):
    """A `<screen>--<view>` scene is another view of a registered screen, with its own four references."""
    _screens(tmp_path, "card")
    _references(tmp_path, "card", "card--history")
    assert practices.coverage_problems(tmp_path, ["card", "card--history"]) == []
    assert practices.coverage_problems(tmp_path, ["card", "card--score"]) == [
        f"card--score-{theme}-{width}.png" for theme in ("dark", "light") for width in (1440, 390)
    ], "a tab scene needs references too"


def test_every_screen_keeps_its_own_scene_and_no_scene_names_a_missing_screen(tmp_path):
    _screens(tmp_path, "card")
    _references(tmp_path, "card", "card--history", "gone")
    assert practices.coverage_problems(tmp_path, ["card--history"]) == ["card"], "a tab scene does not stand in"
    assert practices.coverage_problems(tmp_path, ["card", "gone", "gone--tab"]) == ["gone", "gone--tab"]


def test_research_eval_fails_when_statements_lose_their_own_citations():
    """The release metric uses the citation attached to each statement in the shipping text format."""
    row = {"shape": "text", "run": 0, "statements": 4, "statements_with_a_citation_of_their_own": 3}
    assert practices.grounding_rate([row]) == 0.75
    with pytest.raises(ValueError, match="failed or invalid"):
        practices.grounding_rate([{**row, "error": "provider timed out"}])
