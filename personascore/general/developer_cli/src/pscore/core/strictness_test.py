"""The strict-typing rule: every app module but tests turns on basedpyright's strict mode on its first line."""

from pathlib import Path

import pytest

from pscore.core import strictness

# Files in a temporary folder only: no git, no subprocess.
pytestmark = pytest.mark.unit

STRICT = '# pyright: strict\n"""A module."""\n'
LOOSE = '"""A module."""\n'


def write(root: Path, files: dict[str, str]) -> Path:
    """Write `files` (path under root: text) and return root."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def flagged(root: Path) -> list[str]:
    return [p.path for p in strictness.problems(root)]


def test_a_module_without_the_marker_is_flagged(tmp_path: Path):
    """A new app module with no `# pyright: strict` line is reported by path."""
    root = write(tmp_path, {"personascore/deals/backend/deals.py": LOOSE, "personascore/deals/backend/ok.py": STRICT})
    assert flagged(root) == ["personascore/deals/backend/deals.py"], "only the module without the marker must be flagged"


def test_the_marker_must_be_the_first_line(tmp_path: Path):
    """A marker below the docstring is not where the rule (and the docs) put it, so it is flagged."""
    root = write(tmp_path, {"personascore/a.py": '"""Doc."""\n# pyright: strict\n'})
    assert flagged(root) == ["personascore/a.py"], "a marker after the first line must not count"


def test_tests_helpers_and_empty_files_are_exempt(tmp_path: Path):
    """Tests, conftest, *_testing helpers and empty files are not held to strict mode."""
    root = write(
        tmp_path,
        {
            "personascore/a/x_test.py": LOOSE,
            "personascore/conftest.py": LOOSE,
            "personascore/a/fakes_testing.py": LOOSE,
            "personascore/a/__init__.py": "",
        },
    )
    assert flagged(root) == [], "tests, helpers and empty files must not be flagged"


def test_pscore_and_dependency_folders_are_skipped(tmp_path: Path):
    """Pscore has its own type config, and installed packages are not ours."""
    root = write(
        tmp_path,
        {
            "personascore/general/developer_cli/src/pscore/x.py": LOOSE,
            "personascore/general/frontend/node_modules/pkg/y.py": LOOSE,
            "personascore/.venv/lib/z.py": LOOSE,
        },
    )
    assert flagged(root) == [], "pscore, node_modules and .venv files must be skipped"
