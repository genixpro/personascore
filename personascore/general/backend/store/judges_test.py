"""Workspace isolation and optimistic edits for the Judge library."""

import pytest

from personascore.general.backend.config import Settings
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.store.store_testing import SCOPE
from personascore.ontology.backend.scope import WorkspaceScope

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_only_the_owning_workspace_can_revise_or_archive_a_judge(store):
    config = JudgeConfiguration.standard(Settings())
    saved = await store.judges.create(SCOPE.workspace, "Launch review", config)
    other = WorkspaceScope("workspace_other")
    assert await store.judges.list(other) == []
    assert await store.judges.get(other, saved.id) is None
    assert await store.judges.revise(other, saved.id, 1, "Foreign", config, archived=False) is None
    updated = await store.judges.revise(SCOPE.workspace, saved.id, 1, "Launch review", config, archived=True)
    assert updated is not None and updated.revision == 2
    assert await store.judges.revise(SCOPE.workspace, saved.id, 1, "Stale", config, archived=False) is None
    assert await store.judges.list(SCOPE.workspace) == []
