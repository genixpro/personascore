"""Typed ids: each kind accepts only its own prefix, and fresh ids are well formed and distinct."""

from __future__ import annotations

import re
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from personascore.ontology.backend.ids import JobId, PersonaId, ProjectId, SourceId, WorkspaceId, new_id

pytestmark = pytest.mark.unit

KINDS = [(WorkspaceId, "workspace"), (ProjectId, "proj"), (JobId, "job"), (PersonaId, "per"), (SourceId, "src")]


@pytest.mark.parametrize(("kind", "prefix"), KINDS, ids=[prefix for _, prefix in KINDS])
def test_a_kind_accepts_its_own_ids_and_no_other_kinds(kind: Any, prefix: str):
    adapter = TypeAdapter(kind)
    assert adapter.validate_python(new_id(prefix)).startswith(f"{prefix}_")
    assert adapter.validate_python(f"{prefix}_sample-1") == f"{prefix}_sample-1"
    for wrong in (f"x{prefix}_1", f"{prefix}", f"{prefix}_", f"{prefix}_a b", f"{prefix}_a/b", "", "other_1"):
        with pytest.raises(ValidationError):
            adapter.validate_python(wrong)


def test_a_persona_id_is_not_a_project_id():
    # `per` and `proj` share a first letter; the pattern must tell them apart.
    with pytest.raises(ValidationError):
        TypeAdapter(ProjectId).validate_python("per_1")


def test_fresh_ids_are_the_prefix_and_sixteen_hex_digits_and_do_not_repeat():
    made = {new_id("proj") for _ in range(200)}
    assert len(made) == 200
    assert all(re.fullmatch(r"proj_[0-9a-f]{16}", value) for value in made)
