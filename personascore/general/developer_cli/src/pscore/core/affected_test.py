"""Tests of the risk-based test selection (`affected.py`), on a small fake repository in tmp."""

from __future__ import annotations

from pathlib import Path

import pytest

from pscore.core import affected
from pscore.core.testscan import Suite

pytestmark = pytest.mark.unit

CLI = "personascore/general/developer_cli/src/pscore"


def write(root: Path, files: dict[str, str]) -> None:
    """Create each repository-relative file with its text."""
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@pytest.fixture
def app(tmp_path: Path) -> Path:
    """An app with a chain: values.py <- records.py <- checks.py, each with its test, plus a policy test."""
    write(
        tmp_path,
        {
            "personascore/ontology/backend/values.py": "X = 1\n",
            "personascore/ontology/backend/values_test.py": "def test_v(): ...\n",
            "personascore/ontology/backend/records.py": "from personascore.ontology.backend.values import X\n",
            "personascore/ontology/backend/records_test.py": (
                "from personascore.ontology.backend.records import X\ndef test_r(): ...\n"
            ),
            "personascore/analysis/backend/checks.py": "from personascore.ontology.backend.records import X\n",
            "personascore/analysis/backend/checks_test.py": (
                "from personascore.analysis.backend.checks import X\ndef test_c(): ...\n"
            ),
            "personascore/analysis/backend/checks_edge_test.py": "def test_e(): ...\n",
            "personascore/ontology/backend/taxonomy_test.py": "import pytest\n@pytest.mark.sync\ndef test_t(): ...\n",
            "personascore/documents/frontend/Cite.tsx": "export const C = 1;\n",
            "personascore/documents/frontend/Cite_test.tsx": (
                'import { C } from "@/documents/frontend/Cite";\nit("x", () => {});\n'
            ),
            f"{CLI}/core/ratchet.py": "X = 1\n",
            f"{CLI}/core/gates.py": "from pscore.core import ratchet\n",
            f"{CLI}/core/gates_test.py": "from pscore.core.gates import X\ndef test_g(): ...\n",
        },
    )
    return tmp_path


def test_changed_selects_the_tests_beside_a_file_including_aspect_tests(app: Path) -> None:
    """`x.py` selects `x_test.py` and `x_<aspect>_test.py` in its folder, and nothing that only imports it."""
    sel = affected.select(app, ["personascore/analysis/backend/checks.py"], depth="changed")
    assert sel.files[Suite.backend] == {
        "personascore/analysis/backend/checks_test.py",
        "personascore/analysis/backend/checks_edge_test.py",
    }, f"selected: {dict(sel.files)}"
    assert not sel.whole, "no suite-wide change"


def test_affected_follows_imports_transitively_across_modules(app: Path) -> None:
    """A change to values.py reaches records' test and, through records, the analysis checks' test."""
    sel = affected.select(app, ["personascore/ontology/backend/values.py"], depth="affected")
    assert sel.files[Suite.backend] == {
        "personascore/ontology/backend/values_test.py",
        "personascore/ontology/backend/records_test.py",
        "personascore/analysis/backend/checks_test.py",
    }, f"selected: {dict(sel.files)}"


def test_affected_follows_typescript_and_cli_imports(app: Path) -> None:
    """The frontend's `@/` imports and the CLI's `pscore.*` imports are followed like the backend's."""
    sel = affected.select(app, ["personascore/documents/frontend/Cite.tsx", f"{CLI}/core/ratchet.py"], depth="affected")
    assert sel.files[Suite.frontend] == {"personascore/documents/frontend/Cite_test.tsx"}, f"frontend: {dict(sel.files)}"
    assert sel.files[Suite.cli] == {f"{CLI}/core/gates_test.py"}, f"cli (gates imports ratchet): {dict(sel.files)}"


def test_a_conftest_or_runner_config_change_selects_the_whole_suite(app: Path) -> None:
    """Fixtures and configuration reach tests without imports, so their suite runs in full."""
    sel = affected.select(app, ["personascore/conftest.py"], depth="changed")
    assert sel.whole == {Suite.backend}, f"whole suites: {sel.whole}"
    assert sel.reasons, "the escalation is explained"
    everything = affected.select(app, ["test-tags.toml"], depth="changed")
    assert everything.whole == {Suite.backend, Suite.frontend, Suite.cli}, "the registry touches every suite"


def test_a_change_to_a_file_that_is_not_code_adds_the_tests_that_read_the_repository(app: Path) -> None:
    """A docs change cannot break an import, but it can break a sync, policy or snapshot test."""
    sel = affected.select(app, ["docs/product-design/taxonomy.yaml"], depth="affected")
    assert sel.files[Suite.backend] == {"personascore/ontology/backend/taxonomy_test.py"}, f"selected: {dict(sel.files)}"
