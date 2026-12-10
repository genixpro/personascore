"""Optimizations and candidates: found by their request, counted for the cap, and charged by gradings delivered."""

from __future__ import annotations

from datetime import timedelta

import pytest

from personascore.conftest import WORKSPACE_ID
from personascore.general.backend.store import Store
from personascore.general.backend.store.optimizations import PinnedScorecardRevision
from personascore.general.backend.store.store_testing import SCOPE, candidate, grading, optimization
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import now

SIBLING = ProjectScope(workspace_id=WORKSPACE_ID, project_id="proj_sibling")


@pytest.mark.unit
def test_one_check_of_a_candidate_takes_one_grading_with_each_scorecard():
    cards = [
        PinnedScorecardRevision(scorecard_revision_id="card_1", name="Buyers"),
        PinnedScorecardRevision(scorecard_revision_id="card_2", name="Cold visitor"),
    ]
    assert optimization(cards=cards).gradings_each == 2


@pytest.mark.record_store
@pytest.mark.component
async def test_a_repeated_request_finds_the_optimization_it_started_in_its_own_project(store: Store):
    await store.content_optimizations.insert(SCOPE, optimization("opt_1", request_id="req-1"))
    found = await store.content_optimizations.for_request(SCOPE, "req-1")
    assert found is not None and found.id == "opt_1"
    assert await store.content_optimizations.for_request(SCOPE, "req-2") is None
    assert await store.content_optimizations.for_request(SIBLING, "req-1") is None


@pytest.mark.record_store
@pytest.mark.component
async def test_the_daily_cap_counts_the_whole_organization_s_recent_optimizations(store: Store):
    await store.content_optimizations.insert(SCOPE, optimization("opt_1"))
    old = optimization("opt_2", request_id="req-2", project_id="proj_sibling", created_at=now() - timedelta(hours=30))
    await store.content_optimizations.insert(SIBLING, old)
    recent = optimization("opt_3", request_id="req-3", project_id="proj_sibling")
    await store.content_optimizations.insert(SIBLING, recent)
    assert await store.content_optimizations.count_since(WorkspaceScope(WORKSPACE_ID), now() - timedelta(hours=24)) == 2


@pytest.mark.record_store
@pytest.mark.component
async def test_gradings_delivered_are_counted_across_one_optimization_s_candidates_only(store: Store):
    await store.candidates.insert(SCOPE, candidate("cand_1", gradings=[grading(), grading(60, check=2)]))
    await store.candidates.insert(SCOPE, candidate("cand_2", gradings=[grading(70)]))
    await store.candidates.insert(SCOPE, candidate("cand_3"))
    await store.candidates.insert(SCOPE, candidate("cand_4", optimization_id="opt_other", gradings=[grading()]))
    assert [c.id for c in await store.candidates.for_optimization(SCOPE, "opt_1")] == ["cand_1", "cand_2", "cand_3"]
    assert await store.candidates.gradings_delivered(SCOPE, "opt_1") == 3
    assert await store.candidates.gradings_delivered(SCOPE, "opt_none") == 0
    assert await store.candidates.gradings_delivered(SIBLING, "opt_1") == 0
