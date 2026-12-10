"""Scoring runs: what a run grades with, and the workspace's recent runs are counted for its cap."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from personascore.conftest import WORKSPACE_ID
from personascore.general.backend.store import Store
from personascore.general.backend.store.store_testing import SCOPE, score_run
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope


@pytest.mark.record_store
@pytest.mark.component
async def test_count_since_counts_the_organization_s_runs_across_its_projects(store: Store):
    def at(day: int) -> datetime:
        return datetime(2026, 3, day, 12, tzinfo=UTC)

    sibling = ProjectScope(workspace_id=WORKSPACE_ID, project_id="proj_sibling")
    stranger = ProjectScope(workspace_id="workspace_stranger", project_id="proj_x")
    await store.score_runs.insert(SCOPE, score_run("run_1", created_at=at(1)))
    await store.score_runs.insert(SCOPE, score_run("run_2", created_at=at(5)))
    await store.score_runs.insert(sibling, score_run("run_3", project_id="proj_sibling", created_at=at(5)))
    await store.score_runs.insert(
        stranger, score_run("run_4", workspace_id="workspace_stranger", project_id="proj_x", created_at=at(5))
    )
    assert await store.score_runs.count_since(WorkspaceScope(WORKSPACE_ID), at(4)) == 2
    assert await store.score_runs.count_since(WorkspaceScope(WORKSPACE_ID), at(6)) == 0


@pytest.mark.record_store
@pytest.mark.component
async def test_for_scorecards_lists_only_the_project_s_runs_graded_with_those_revisions_newest_first(store: Store):
    def at(day: int) -> datetime:
        return datetime(2026, 3, day, 12, tzinfo=UTC)

    sibling = ProjectScope(workspace_id=WORKSPACE_ID, project_id="proj_sibling")
    await store.score_runs.insert(SCOPE, score_run("run_1", scorecard_revision_ids=["card_1"], created_at=at(1)))
    await store.score_runs.insert(SCOPE, score_run("run_2", scorecard_revision_ids=["card_2"], created_at=at(3)))
    await store.score_runs.insert(SCOPE, score_run("run_3", scorecard_revision_ids=["card_9"], created_at=at(2)))
    await store.score_runs.insert(SCOPE, score_run("run_4", scorecard_revision_ids=[], cards=[], created_at=at(4)))
    await store.score_runs.insert(
        sibling, score_run("run_5", project_id="proj_sibling", scorecard_revision_ids=["card_1"], created_at=at(5))
    )
    found = await store.score_runs.for_scorecards(SCOPE, ["card_1", "card_2"])
    assert [run.id for run in found] == ["run_2", "run_1"]
