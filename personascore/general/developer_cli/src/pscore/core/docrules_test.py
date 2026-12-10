"""Every Pydantic model has a docstring and every field a Field(description=...)."""

import ast
from pathlib import Path

import pytest

from pscore.core import docrules

# The model-documentation rule, run on in-memory source and files in tmp_path.
pytestmark = pytest.mark.unit


SOURCE = '''
from typing import Annotated, ClassVar
from pydantic import BaseModel, Field

class Base(BaseModel):
    """Documented."""
    ok: int = Field(description="fine")
    also_ok: Annotated[str, Field(description="fine too")]
    bare: int
    no_desc: int = Field(default=1)
    _private: int = 0
    kind: ClassVar[str] = "x"
    model_config = {"frozen": True}

class Child(Base):
    extra: str = "x"

class NotAModel:
    plain: int
'''


def rules(found: list) -> list[tuple[int, str]]:
    return [(f.line, f.rule) for f in found]


def test_models_are_found_through_inheritance():
    """A class deriving from a model through another app class is a model too; plain classes are not."""
    models = docrules.model_names([ast.parse(SOURCE)])
    assert models == {"Base", "Child"}, f"expected Base and Child as models, got {models}"


def test_undescribed_fields_and_undocumented_models_are_reported():
    """Bare fields, Field() without description and missing docstrings are findings; the rest is not."""
    tree = ast.parse(SOURCE)
    found = docrules.findings_in(tree, "m.py", docrules.model_names([tree]))
    got = [f.message for f in found]
    assert got == [
        "Base.bare has no Field(description=...)",
        "Base.no_desc has no Field(description=...)",
        "model Child has no docstring",
        "Child.extra has no Field(description=...)",
    ], f"unexpected findings: {got}"


def test_scan_skips_tests_frontend_and_the_cli(tmp_path: Path):
    """Only app backend code is checked; tests, the web app and the developer CLI are not."""
    bad = "from pydantic import BaseModel\nclass M(BaseModel):\n    x: int\n"
    for rel in (
        "personascore/deals/backend/m.py",
        "personascore/deals/backend/m_test.py",
        "personascore/general/frontend/m.py",
        "personascore/general/developer_cli/m.py",
    ):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(bad)
    paths = sorted({f.path for f in docrules.scan(tmp_path)})
    assert paths == ["personascore/deals/backend/m.py"], f"expected only the backend module checked, got {paths}"
