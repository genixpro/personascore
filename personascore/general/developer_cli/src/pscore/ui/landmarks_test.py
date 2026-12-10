"""Where a screen's headings, buttons, links and fields sit, compared with the reference by name and position.

The pixel comparison must tolerate anti-aliasing, so it let a 340px move of "Try again" pass as under 0.1% of the
screen. Positions carry no rendering noise, so these comparisons are tight.
"""

import pytest

from pscore.ui.landmarks import TOLERANCE_PX, Landmark, landmark_changes, read_layout, write_layout

pytestmark = pytest.mark.unit

RETRY = Landmark("button", "Try again", 877, 125, 78, 28)
LINK = Landmark("link", "All personas", 1312, 129, 79, 20)


def test_an_unchanged_screen_and_rendering_noise_pass():
    """A pixel or two of drift from font rendering is not a change."""
    nudged = Landmark("button", "Try again", 877 + TOLERANCE_PX, 125 - 1, 78, 28)
    assert landmark_changes([RETRY, LINK], [nudged, LINK]) == []


def test_a_moved_control_is_reported_with_its_distance():
    """The change the pixel comparison missed: a button moved along its row."""
    moved = Landmark("button", "Try again", 1217, 125, 78, 28)
    assert landmark_changes([RETRY, LINK], [moved, LINK]) == ["button 'Try again' moved 340px right"]


def test_resized_renamed_added_and_removed_landmarks_are_reported():
    """A wider field, a relabelled button, a new link and a lost heading each say what happened."""
    field = Landmark("field", "One-time API key", 290, 242, 173, 38)
    reference = [field, Landmark("button", "Hide secret", 290, 292, 112, 38), Landmark("heading", "Keys", 0, 0, 9, 9)]
    current = [
        Landmark("field", "One-time API key", 290, 242, 640, 38),
        Landmark("button", "Hide key", 290, 292, 112, 38),
        Landmark("link", "Docs", 9, 9, 9, 9),
    ]
    assert landmark_changes(reference, current) == [
        "field 'One-time API key' resized 467px wider",
        "button 'Hide secret' is gone",
        "heading 'Keys' is gone",
        "button 'Hide key' is new",
        "link 'Docs' is new",
    ]


def test_repeated_names_are_matched_in_order():
    """Rows often share a button's name ("Revoke key"), so the nth one is compared with the nth one."""
    first, second = Landmark("button", "Revoke", 10, 100, 60, 28), Landmark("button", "Revoke", 10, 200, 60, 28)
    lower = Landmark("button", "Revoke", 10, 260, 60, 28)
    assert landmark_changes([first, second], [first, lower]) == ["button 'Revoke' moved 60px down"]


def test_a_layout_reads_back_as_written(tmp_path):
    """References are JSON by width, one file per scene, shared by both themes."""
    path = tmp_path / "team.layout.json"
    write_layout(path, {390: [RETRY], 1440: [RETRY, LINK]})
    assert read_layout(path) == {390: [RETRY], 1440: [RETRY, LINK]}
    assert read_layout(tmp_path / "missing.layout.json") is None
