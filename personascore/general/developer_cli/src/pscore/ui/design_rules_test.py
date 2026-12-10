"""The visual system's per-screen rules and the allowances that may only shrink.

One primary action, at most one featured surface, content in cards, controls no wider than the form measure, and a
header whose actions are laid out the same way on every screen.
"""

import pytest

from pscore.ui.design_rules import (
    ALLOWANCES,
    BARE_CONTENT,
    SOURCE,
    WIDE_CONTROL,
    HeaderControl,
    ScreenCounts,
    broken_rules,
    design_findings,
    stale_allowances,
)
from pscore.ui.scenes import load_scenes

pytestmark = pytest.mark.unit


def test_a_screen_with_one_primary_and_one_featured_surface_passes():
    """One primary action and one featured surface is the rule, not a breach of it."""
    assert design_findings(ScreenCounts(primary_actions=1, featured_surfaces=1)) == []


def test_a_screen_with_no_primary_action_is_allowed():
    """A screen whose purpose is reading (a result, a profile) may have no primary action."""
    assert design_findings(ScreenCounts(primary_actions=0, featured_surfaces=0)) == []


def test_two_primary_actions_on_one_screen_are_a_finding():
    """Two Night buttons compete: the reader cannot tell what the screen is for."""
    findings = design_findings(ScreenCounts(primary_actions=2, featured_surfaces=0))
    assert findings == ["design: 2 primary actions, at most 1 per screen (docs/design/visual-system.md)"]


def test_two_featured_surfaces_on_one_screen_are_a_finding():
    """The hard shadow marks the one thing a view leads with; two cancel each other out."""
    findings = design_findings(ScreenCounts(primary_actions=1, featured_surfaces=2))
    assert findings == ["design: 2 featured surfaces, at most 1 per screen (docs/design/visual-system.md)"]


def test_content_outside_any_card_is_a_finding_that_quotes_it():
    """Fields, text and buttons laid straight on the page are the flat look the spec forbids; quote them to find."""
    counts = ScreenCounts(primary_actions=0, featured_surfaces=0, bare_content=("Integration name", "Create key"))
    assert design_findings(counts) == [
        "design: 2 pieces of content sit on the page outside a card, e.g. 'Integration name', 'Create key' "
        "(docs/design/visual-system.md#surfaces-and-elevation)"
    ]


def test_a_single_piece_of_bare_content_is_counted_in_the_singular():
    """The finding is read by people fixing the screen; it says "1 piece", not "1 pieces"."""
    counts = ScreenCounts(primary_actions=0, featured_surfaces=0, bare_content=("No research yet.",))
    assert design_findings(counts)[0].startswith("design: 1 piece of content sits on the page outside a card")


def test_a_control_wider_than_the_form_measure_is_a_finding():
    """A field or button stretched across a wide screen reads as a bar, not a control."""
    counts = ScreenCounts(primary_actions=0, featured_surfaces=0, wide_controls=("btn 1152px 'Create key'",))
    assert design_findings(counts) == [
        "design: 1 control wider than the form measure: btn 1152px 'Create key' "
        "(docs/design/visual-system.md#surfaces-and-elevation)"
    ]


def test_an_allowance_hides_only_the_rule_it_names():
    """A screen still waiting to be moved onto the kit is excused one rule, never the others."""
    counts = ScreenCounts(primary_actions=2, featured_surfaces=0, bare_content=("Ada",), wide_controls=("btn",))
    findings = design_findings(counts, allowed=frozenset({BARE_CONTENT}))
    assert [f.split(":")[1].split(" ")[2] for f in findings] == ["primary", "control"]


def test_broken_rules_names_each_rule_a_screen_breaks():
    """The audit records which rules each scene broke, so it can tell an allowance that is no longer needed."""
    counts = ScreenCounts(primary_actions=1, featured_surfaces=0, bare_content=("Ada",))
    assert broken_rules(counts) == {BARE_CONTENT}


def test_an_allowance_the_screen_no_longer_needs_is_a_finding():
    """Allowances only shrink: once a screen is fixed, its allowance must go so the rule guards it again."""
    allowances = {"team": frozenset({BARE_CONTENT, WIDE_CONTROL}), "billing": frozenset({BARE_CONTENT})}
    stale = stale_allowances({("team", BARE_CONTENT), ("billing", BARE_CONTENT)}, allowances)
    assert stale == [f"team: allowance for {WIDE_CONTROL} is no longer needed; remove it from ALLOWANCES ({SOURCE})"]


def test_every_allowance_names_a_scene_the_audit_renders_and_a_known_rule():
    """A misspelt scene or rule would excuse nothing and never go stale, so the list is checked against both."""
    scenes = {scene.name for scene in load_scenes()}
    assert set(ALLOWANCES) <= scenes
    assert set().union(*ALLOWANCES.values()) <= {BARE_CONTENT, WIDE_CONTROL}


HEADER = "docs/design/visual-system.md#the-screen-header"


def header(*controls: HeaderControl) -> list[str]:
    """The findings for a screen whose only notable part is a header holding `controls`."""
    return design_findings(ScreenCounts(primary_actions=0, featured_surfaces=0, header_controls=controls))


def test_a_header_with_its_actions_in_their_slots_passes():
    """Secondaries as default-size buttons and one primary in the primary slot is the header the spec draws."""
    assert (
        header(
            HeaderControl("New committee", slot="secondary"),
            HeaderControl("Add persona", slot="primary", primary=True),
        )
        == []
    )


def test_a_text_link_among_the_header_actions_is_a_finding():
    """A plain link beside buttons is the mix that made headers differ; a guide link is a secondary button too."""
    assert header(HeaderControl("Developer guide", slot="secondary", link=True)) == [
        f"design: header action 'Developer guide' is a text link; header actions are buttons ({HEADER})"
    ]


def test_a_small_header_action_is_a_finding():
    """Header actions share one size, so the row looks the same on every screen."""
    assert header(HeaderControl("Share", slot="secondary", small=True)) == [
        f"design: header action 'Share' is small; header actions are the default size ({HEADER})"
    ]


def test_a_primary_action_outside_the_primary_slot_is_a_finding():
    """The primary sits at the far end of the row on every screen, which only the primary slot guarantees."""
    assert header(HeaderControl("Score a page", slot="secondary", primary=True)) == [
        f"design: header action 'Score a page' is primary but not in the primary slot ({HEADER})"
    ]


def test_a_secondary_action_in_the_primary_slot_is_a_finding():
    """The far end of the row is where a founder looks for the screen's main task; a lesser action there misleads."""
    assert header(HeaderControl("Research again", slot="primary")) == [
        f"design: header action 'Research again' is in the primary slot but is not primary ({HEADER})"
    ]


def test_a_control_outside_the_header_slots_is_a_finding():
    """Only the slots fix the order of the row; anything else in it was composed by the screen."""
    assert header(HeaderControl("All personas", slot="")) == [
        f"design: header action 'All personas' is outside the header's slots ({HEADER})"
    ]


def test_more_than_three_secondary_actions_is_a_finding():
    """A fourth secondary action belongs in a Menu, or the row crowds the title."""
    findings = header(*(HeaderControl(name, slot="secondary") for name in ("A", "B", "C", "D")))
    assert findings == [f"design: 4 secondary actions in the header, at most 3; put the rest in a Menu ({HEADER})"]


def test_the_view_switch_is_not_held_to_the_button_rules():
    """The view switch is a segmented control in its own slot, not an action."""
    assert header(HeaderControl("Grid", slot="view", link=True, small=True)) == []


FRAME = "docs/design/visual-system.md#the-screen-frame"


def test_a_screen_in_any_state_sits_in_the_page_frame_with_its_title():
    """An error or empty state drawn alone loses the frame and title, so the founder cannot tell where they are."""
    unframed = design_findings(ScreenCounts(primary_actions=0, featured_surfaces=0, framed=False, titled=False))
    assert unframed == [f"design: the screen is not inside the page frame (Page) ({FRAME})"]
    untitled = design_findings(ScreenCounts(primary_actions=0, featured_surfaces=0, titled=False))
    assert untitled == [f"design: the screen has no title; keep its ScreenHeader in every state ({FRAME})"]
    assert design_findings(ScreenCounts(primary_actions=0, featured_surfaces=0)) == []
