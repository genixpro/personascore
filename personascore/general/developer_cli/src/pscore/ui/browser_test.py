"""A changed frontend always gets reviewed, including shared dependencies and design tokens."""

import pytest

from pscore.ui.browser import touches_ui

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("personascore/workspace/frontend/ProjectsScreen.tsx", True),
        ("pnpm-lock.yaml", True),
        ("personascore/general/frontend/styles/tokens.json", True),
        ("personascore/workspace/backend/projects.py", False),
    ],
)
def test_ui_changes_select_the_browser_gate(path, expected):
    """Production UI inputs select a real browser run."""
    assert touches_ui([path]) is expected, path
