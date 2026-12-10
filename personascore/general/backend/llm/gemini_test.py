"""Gemini gets the agents' schemas unchanged, except an enum too long for it, which becomes a described string."""

from __future__ import annotations

from enum import StrEnum
from typing import cast

import pytest
from pydantic import BaseModel, Field, create_model

from personascore.general.backend.config import Settings
from personascore.general.backend.llm.gemini import MAX_ENUM_VALUES, LooseEnumTransformer, gemini_model, is_gemini

pytestmark = pytest.mark.unit

# Built from a mapping, as the ontology builds its taxonomy enums; the cast tells the type checker it is an enum class.
Long = cast("type[StrEnum]", StrEnum("Long", {f"kind_{i}": f"kind_{i}" for i in range(MAX_ENUM_VALUES + 1)}))
Short = StrEnum("Short", {"lease": "lease", "contract": "contract"})


def schema_of(model: type[BaseModel]) -> dict[str, object]:
    """The JSON Schema Gemini is sent for `model`."""
    return LooseEnumTransformer(model.model_json_schema()).walk()


def test_a_long_enum_becomes_a_string_that_lists_its_values():
    """Gemini rejects very long enums; the values move into the description, so the model still sees them."""
    model = create_model("M", kind=(Long, Field(description="The document's type.")))
    # Pydantic puts an enum under $defs and refers to it, so the loosened definition is found there.
    loosened = schema_of(model)["$defs"]["Long"]  # pyright: ignore[reportIndexIssue]
    assert loosened["type"] == "string" and "enum" not in loosened, f"expected a plain string, got {loosened}"  # pyright: ignore[reportIndexIssue]
    assert loosened["description"].startswith("Exactly one of: kind_0,"), loosened  # pyright: ignore[reportIndexIssue]


def test_a_short_enum_is_left_constrained():
    """Enums Gemini accepts (attributes, entity types) keep their constraint."""

    class M(BaseModel):
        kind: Short = Field(description="d")

    assert "enum" in str(schema_of(M)), "a short enum must stay an enum"


def test_the_model_id_decides_the_provider():
    """Gemini ids start with gemini; everything else is Claude."""
    assert is_gemini("gemini-3.8-flash") and not is_gemini("claude-opus-5-5")


def test_gemini_models_carry_the_loosening_transformer():
    """The model is built with the transformer, so every agent's schema passes through it."""
    model = gemini_model("gemini-3.8-flash", Settings(gcp_project="test-project", vertex_access_token="test-token"))
    assert model.profile.get("json_schema_transformer") is LooseEnumTransformer
