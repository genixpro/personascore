"""Tests of reading tests' tags from source and the "tests: tagged" rules (`testscan.py`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pscore.core import testscan, testtags
from pscore.core.testscan import Suite

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[6]
REGISTRY = testtags.load(REPO_ROOT)
BACKEND = "personascore/analysis/backend/checks_test.py"
CLI = "personascore/general/developer_cli/src/pscore/core/x_test.py"
WEB = "personascore/documents/frontend/Cite_test.tsx"


def rules(path: str, text: str) -> list[str]:
    """The rule names the scan reports for one file, in order."""
    file = testscan.scan_python(path, text) if path.endswith(".py") else testscan.scan_ts(path, text)
    return [f.rule for f in testscan.problems(file, REGISTRY)]


def test_suite_and_module_follow_from_the_path() -> None:
    """Part and module are never written in a test: they come from where the file lives."""
    assert testscan.suite_of(BACKEND) is Suite.backend, BACKEND
    assert testscan.suite_of(WEB) is Suite.frontend, WEB
    assert testscan.suite_of(CLI) is Suite.cli, CLI
    assert testscan.module_of(BACKEND) == "analysis", BACKEND
    assert testscan.module_of(CLI) is None, "the CLI is not an app module"


def test_python_tags_are_the_union_of_module_class_and_function_marks() -> None:
    """Pytest merges pytestmark, class marks and function marks; the scan does the same."""
    text = """
import pytest
pytestmark = [pytest.mark.component, pytest.mark.record_store, pytest.mark.asyncio(loop_scope="module")]

@pytest.mark.slow
@pytest.mark.parametrize("x", [1])
async def test_a(store, x): ...

@pytest.mark.sample_data
class TestB:
    pytestmark = pytest.mark.snapshot
    def test_c(self): ...
"""
    file = testscan.scan_python(BACKEND, text)
    got = {t.name: set(t.tags) for t in file.tests}
    assert got == {
        "test_a": {"component", "record_store", "slow"},
        "TestB::test_c": {"component", "record_store", "sample_data", "snapshot"},
    }, f"builtin marks (asyncio, parametrize) are not tags; got {got}"


def test_a_python_test_needs_exactly_one_level() -> None:
    """No level, or two (a module `unit` merged with a function `integration`), is reported."""
    none = "import pytest\ndef test_a(): ...\n"
    assert rules(BACKEND, none) == ["level"], "an untagged test"
    two = "import pytest\npytestmark = pytest.mark.unit\n@pytest.mark.integration\ndef test_a(): ...\n"
    assert rules(BACKEND, two) == ["level"], "marks merge, so a per-test level cannot override the module's"


def test_unknown_tags_and_two_kinds_are_reported() -> None:
    """Tags must be in the registry, and a kind is at most one."""
    text = "import pytest\npytestmark = [pytest.mark.unit, pytest.mark.snapshot, pytest.mark.sync, pytest.mark.fast]\n"
    text += "def test_a(): ...\n"
    assert sorted(rules(BACKEND, text)) == ["kind", "unknown-tag"], "fast is unknown; snapshot and sync are two kinds"


def test_a_test_taking_the_store_must_declare_record_store() -> None:
    """Taking the store or deal fixture means a real MongoDB, so the test says so."""
    text = "import pytest\npytestmark = pytest.mark.component\nasync def test_a(store): ...\n"
    assert rules(BACKEND, text) == ["needs"], "store without record_store"
    tagged = "import pytest\npytestmark = [pytest.mark.component, pytest.mark.record_store]\nasync def test_a(store): ...\n"
    assert rules(BACKEND, tagged) == [], "declared, so clean"


def test_a_cli_test_that_starts_processes_must_declare_subprocess() -> None:
    """Calling run_cli or subprocess, or taking the repo fixture, means processes; a local named repo does not."""
    calls = "import pytest\npytestmark = pytest.mark.integration\ndef test_a(tmp_path): run_cli('x', cwd=tmp_path)\n"
    assert rules(CLI, calls) == ["needs"], "run_cli without subprocess"
    local = "import pytest\npytestmark = pytest.mark.unit\ndef test_a(tmp_path):\n    repo = tmp_path\n"
    assert rules(CLI, local) == [], "a variable called repo is not the fixture"


def test_a_vitest_file_carries_one_level_in_its_header_and_dom_matches_jsdom() -> None:
    """The header holds the level; `dom` is present exactly when the file runs in jsdom."""
    good = "// @vitest-environment jsdom\n// @module-tag component\n// @module-tag dom\nit('renders', () => {});\n"
    assert rules(WEB, good) == [], "a well-tagged component file"
    no_dom = "// @vitest-environment jsdom\n// @module-tag component\nit('renders', () => {});\n"
    assert rules(WEB, no_dom) == ["dom"], "jsdom without the dom tag"
    no_level = "// @module-tag dom\nit('x', () => {});\n"
    assert sorted(rules(WEB, no_level)) == ["dom", "level"], "no level, and dom without jsdom"


def test_a_vitest_test_can_add_tags_of_its_own() -> None:
    """`it(title, { tags: [...] }, fn)` adds to the file's tags, and those tags are checked too."""
    text = "// @module-tag integration\nit('fast', () => {});\nit(\"loads\", { tags: ['slow'] }, async () => {});\n"
    text += "it('bad', { tags: ['sloww'] }, () => {});\n"
    file = testscan.scan_ts(WEB, text)
    got = {t.name: set(t.tags) for t in file.tests}
    assert got == {"fast": {"integration"}, "loads": {"integration", "slow"}, "bad": {"integration", "sloww"}}, got
    assert rules(WEB, text) == ["unknown-tag"], "a misspelt per-test tag is reported"
