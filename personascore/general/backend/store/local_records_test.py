"""File repositories preserve scoped, validated records across process boundaries."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from personascore.general.backend.store.local_records import FileRepository
from personascore.general.backend.store.personas import Persona
from personascore.ontology.backend.scope import ProjectScope

pytestmark = [pytest.mark.unit]
SCOPE = ProjectScope(workspace_id="workspace_a", project_id="proj_a")


async def test_a_reopened_file_repository_preserves_the_record_in_its_scope(tmp_path: Path):
    """A neighboring project cannot retrieve a persisted persona by its ID."""
    persona = Persona(
        id="per_a", name="Buyer", created_by="local", workspace_id=SCOPE.workspace_id, project_id=SCOPE.project_id
    )
    await FileRepository(tmp_path, Persona).insert(SCOPE, persona)
    reopened = FileRepository(tmp_path, Persona)
    assert await reopened.get(SCOPE, persona.id) == persona
    other = ProjectScope(workspace_id="workspace_a", project_id="proj_b")
    assert await reopened.get(other, persona.id) is None


async def test_an_invalid_model_cannot_be_written(tmp_path: Path):
    """Revalidate at the boundary even when model_copy bypassed Pydantic validation."""
    persona = Persona(
        id="per_a", name="Buyer", created_by="local", workspace_id=SCOPE.workspace_id, project_id=SCOPE.project_id
    )
    repository = FileRepository(tmp_path, Persona)
    with pytest.raises(ValidationError, match="default_committee_weight"):
        await repository.insert(SCOPE, persona.model_copy(update={"default_committee_weight": 99}))
    assert await repository.list(SCOPE) == []


async def test_a_replacement_refuses_a_stale_value(tmp_path: Path):
    """A concurrent writer cannot overwrite a change it has not read."""
    repository = FileRepository(tmp_path, Persona)
    persona = await repository.insert(
        SCOPE,
        Persona(id="per_a", name="Buyer", created_by="local", workspace_id=SCOPE.workspace_id, project_id=SCOPE.project_id),
    )
    revised = persona.model_copy(update={"name": "New role"})
    assert await repository.replace(SCOPE, persona, revised) == revised
    with pytest.raises(ValueError, match="changed since it was read"):
        await repository.replace(SCOPE, persona, persona)
    assert await repository.list(SCOPE) == [revised]
