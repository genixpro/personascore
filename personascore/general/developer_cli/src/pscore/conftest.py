"""Register the shared tag taxonomy before pytest parses CLI test selections."""

import pytest

from pscore import env
from pscore.core import testtags


def pytest_configure(config: pytest.Config) -> None:
    """Keep strict marker validation in sync with the app suites."""
    for tag in testtags.load(env.REPO_ROOT).tags.values():
        config.addinivalue_line("markers", f"{tag.name}: {tag.description}")
