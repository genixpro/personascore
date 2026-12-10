"""The data-access rule: only repository modules use database drivers, and the legacy list only shrinks."""

from pathlib import Path

import pytest

from pscore.core import dataaccess


def make(root: Path, files: dict[str, str], legacy: dict[str, int] | None = None) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    table = "".join(f'"{p}" = {n}\n' for p, n in (legacy or {}).items())
    (root / "pyproject.toml").write_text(f"[tool.pscore.data-access.legacy]\n{table}")
    return root


RAW = 'from pymongo import ASCENDING\n\nasync def f(store):\n    return await store.db["runs"].find_one({})\n'


def messages(root: Path) -> list[str]:
    return [str(p) for p in dataaccess.problems(root)]


# The tests here are at different levels, so each carries its own tags and the file has no pytestmark
# (CONTRIBUTING.md, "Writing tags").


@pytest.mark.unit
def test_each_kind_of_direct_access_is_counted():
    """Driver imports, `.db` attributes, bare `db[...]` and `get_db()` each count once, at their line."""
    source = "import pymongo\nfrom motor import x\na = store.db\nb = db['x']\nc = get_db()\nd = s.get_db()\n"
    source += "import sqlite3\nfrom psycopg.conninfo import make_conninfo\n"
    found = dataaccess.violations_in(source, "m.py")
    assert [v.line for v in found] == list(range(1, 9)), f"expected one violation per line 1-8, got {found}"


@pytest.mark.unit
def test_store_methods_and_other_names_are_not_counted():
    """Going through the store, or names that merely contain "db", is fine."""
    source = "x = await store.find(Doc, deal_id)\ndbx = 1\ny = store.dbname\nz = mydb['a']\n"
    assert dataaccess.violations_in(source, "m.py") == [], "store calls and look-alike names must not be flagged"


@pytest.mark.unit
def test_new_direct_access_outside_repositories_fails(tmp_path: Path):
    """A file not on the legacy list may not reach MongoDB directly."""
    root = make(tmp_path, {"personascore/analysis/backend/x.py": RAW})
    found = messages(root)
    assert len(found) == 1, f"expected one problem, got {found}"
    assert "personascore/analysis/backend/x.py: 2 direct" in found[0], f"expected x.py with 2 accesses, got {found}"


@pytest.mark.unit
def test_repositories_tests_and_other_layers_are_exempt(tmp_path: Path):
    """Repository modules, tests, helpers, conftest, the frontend and the developer CLI are not checked."""
    root = make(
        tmp_path,
        {
            "personascore/general/backend/store/store.py": RAW,
            "personascore/general/backend/work/leases.py": RAW,
            "personascore/analysis/backend/x_test.py": RAW,
            "personascore/analysis/backend/x_testing.py": RAW,
            "personascore/conftest.py": RAW,
            "personascore/general/developer_cli/src/pscore/core/mongo.py": RAW,
        },
    )
    assert messages(root) == [], "exempt files must not be reported"


@pytest.mark.unit
def test_legacy_files_may_keep_but_not_grow_their_count(tmp_path: Path):
    """A listed file at its count passes; one more access fails."""
    root = make(tmp_path, {"personascore/a.py": RAW}, legacy={"personascore/a.py": 2})
    assert messages(root) == [], "a legacy file at its listed count must pass"
    (root / "personascore/a.py").write_text(RAW + "e = store.db\n")
    found = messages(root)
    assert len(found) == 1, f"expected one problem, got {found}"
    assert "3 direct database access(es), 2 allowed" in found[0], f"expected the grown count, got {found}"


@pytest.mark.unit
def test_legacy_counts_must_be_lowered_when_code_is_cleaned(tmp_path: Path):
    """The list is a ratchet: a lower count, or a clean file still listed, must be written back."""
    root = make(
        tmp_path,
        {"personascore/a.py": "from pymongo import ASCENDING\n", "personascore/b.py": "x = 1\n"},
        legacy={"personascore/a.py": 2, "personascore/b.py": 1},
    )
    found = messages(root)
    assert any('set "personascore/a.py" = 1' in m for m in found), f"expected a lower-the-count hint for a.py, got {found}"
    assert any('remove the "personascore/b.py" line' in m for m in found), f"expected a remove hint for b.py, got {found}"


@pytest.mark.component
@pytest.mark.policy
def test_the_repository_matches_its_legacy_list():
    """The real tree agrees with the root pyproject.toml's legacy list."""
    root = Path(__file__).resolve().parents[6]  # the repository root
    assert messages(root) == [], "run `pscore lint` and follow its hints for the data-access check"
