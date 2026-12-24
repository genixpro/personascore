"""Register the shared tag taxonomy before pytest parses CLI test selections."""

import pytest
from typer import rich_utils

from pscore import env
from pscore.core import testtags

# Typer styles its output whenever GITHUB_ACTIONS or FORCE_COLOR is set, even when a test captures it, and the codes
# split the words a test looks for. Read plain output everywhere.
rich_utils.FORCE_TERMINAL = False


def pytest_configure(config: pytest.Config) -> None:
    """Keep strict marker validation in sync with the app suites."""
    for tag in testtags.load(env.REPO_ROOT).tags.values():
        config.addinivalue_line("markers", f"{tag.name}: {tag.description}")
