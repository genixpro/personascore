"""The audit's scenes: what each says to open, break or press, and that a misspelt one is refused, not ignored."""

import pytest

from pscore.ui.scenes import SCENES_FILE, Scene, Step, load_scenes, parse_scenes

pytestmark = pytest.mark.unit


def test_a_plain_scene_opens_an_address_and_waits_for_its_text():
    """Three items are a name, an address and the text that says the screen is ready, with nothing else done."""
    (scene,) = parse_scenes('[["team", "/w/workspace_demo/settings/members", "Teammate email"]]')
    assert scene == Scene("team", "/w/workspace_demo/settings/members", "Teammate email")
    assert (scene.fail, scene.steps) == ({}, ())


def test_a_scene_can_fail_reads_and_take_steps_before_it_is_checked():
    """Error states need a read to fail, and states such as a new key's secret need presses first."""
    (scene,) = parse_scenes(
        """[["api-keys--issued", "/w/k", "Save your new key", {
            "fail": {"/api/workspaces/workspace_demo/team": 503},
            "steps": [["fill", "Integration name", "Deploy bot"], ["choose", "Access", "All"], ["press", "Create key"]]
        }]]"""
    )
    assert scene.fail == {"/api/workspaces/workspace_demo/team": 503}
    assert scene.steps == (
        Step("fill", "Integration name", "Deploy bot"),
        Step("choose", "Access", "All"),
        Step("press", "Create key"),
    )


@pytest.mark.parametrize(
    "options",
    ['{"fial": {}}', '{"steps": [["click", "Save"]]}', '{"steps": [["fill", "Name"]]}', '{"fail": {"/api/x": 200}}'],
)
def test_a_misspelt_option_step_or_status_is_refused(options):
    """A scene that silently skipped its failure or its steps would audit the wrong state and still pass."""
    with pytest.raises(ValueError, match=r"^s: "):
        parse_scenes(f'[["s", "/", "ready", {options}]]')


def test_scene_names_are_unique():
    """Each name labels the scene's captures and its changes in the report, so two scenes may not share one."""
    with pytest.raises(ValueError, match="twice"):
        parse_scenes('[["a", "/", "x"], ["a", "/b", "y"]]')


def test_the_checked_in_scenes_load():
    """The audit's own list parses, so a mistake in it fails here before a browser starts."""
    assert len(load_scenes()) == len(parse_scenes(SCENES_FILE.read_text()))
