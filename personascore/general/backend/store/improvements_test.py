"""Improvements and versions: one record for both kinds, found by request, capped and decided once."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import ValidationError

from personascore.conftest import WORKSPACE_ID
from personascore.general.backend.store import Store
from personascore.general.backend.store.improvements import ImprovementDecision, PinnedScorecardRevision, Standing
from personascore.general.backend.store.store_testing import (
    SCOPE,
    ai_improvement,
    grading,
    human_improvement,
    version,
)
from personascore.ontology.backend.enums import ImprovementMode
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import now

SIBLING = ProjectScope(workspace_id=WORKSPACE_ID, project_id="proj_sibling")


@pytest.mark.unit
def test_one_check_of_a_version_takes_one_grading_with_each_scorecard():
    cards = [
        PinnedScorecardRevision(scorecard_revision_id="card_1", name="Buyers"),
        PinnedScorecardRevision(scorecard_revision_id="card_2", name="Cold visitor"),
    ]
    assert ai_improvement(cards=cards).gradings_each == 2


@pytest.mark.unit
def test_each_kind_holds_only_what_it_needs():
    assert ai_improvement().plan.rounds == 2
    with pytest.raises(ValueError, match="not written by AI"):
        _ = human_improvement().plan
    with pytest.raises(ValidationError, match="needs its plan"):
        human_improvement(ai=ai_improvement().ai)
    with pytest.raises(ValidationError, match="starting score"):
        human_improvement(starting_version_id=None)


@pytest.mark.record_store
@pytest.mark.component
async def test_both_kinds_are_listed_together(store: Store):
    await store.improvements.insert(SCOPE, ai_improvement("imp_1"))
    await store.improvements.insert(SCOPE, human_improvement("imp_2"))
    found = await store.improvements.list(SCOPE)
    assert [(i.id, i.mode) for i in found] == [("imp_1", ImprovementMode.ai), ("imp_2", ImprovementMode.human)]


@pytest.mark.record_store
@pytest.mark.component
async def test_a_repeated_request_finds_the_improvement_it_started_in_its_own_project(store: Store):
    await store.improvements.insert(SCOPE, ai_improvement("imp_1", request_id="req-1"))
    found = await store.improvements.for_request(SCOPE, "req-1")
    assert found is not None and found.id == "imp_1"
    assert await store.improvements.for_request(SCOPE, "req-2") is None
    assert await store.improvements.for_request(SIBLING, "req-1") is None


@pytest.mark.record_store
@pytest.mark.component
async def test_the_daily_cap_counts_only_the_workspace_s_recent_ai_improvements(store: Store):
    await store.improvements.insert(SCOPE, ai_improvement("imp_1"))
    await store.improvements.insert(SCOPE, human_improvement("imp_h"))
    old = ai_improvement("imp_2", request_id="req-2", project_id="proj_sibling", created_at=now() - timedelta(hours=30))
    await store.improvements.insert(SIBLING, old)
    await store.improvements.insert(SIBLING, ai_improvement("imp_3", request_id="req-3", project_id="proj_sibling"))
    assert await store.improvements.ai_count_since(WorkspaceScope(WORKSPACE_ID), now() - timedelta(hours=24)) == 2


@pytest.mark.record_store
@pytest.mark.component
async def test_a_standing_moves_the_leader_and_progress_but_keeps_the_plan(store: Store):
    await store.improvements.insert(SCOPE, ai_improvement("imp_1"))
    await store.improvements.record_standing(
        SCOPE, "imp_1", Standing(best_version_id="ver_2", best_score=71, rounds_done=2, final_check_completed=True)
    )
    saved = await store.improvements.get(SCOPE, "imp_1")
    assert saved is not None and saved.best_version_id == "ver_2" and saved.best_score == 71
    assert saved.plan.rounds_done == 2 and saved.plan.final_check_completed and saved.plan.rounds == 2


@pytest.mark.record_store
@pytest.mark.component
async def test_only_the_first_decision_is_recorded(store: Store):
    await store.improvements.insert(SCOPE, human_improvement("imp_2"))
    assert await store.improvements.decide(SCOPE, "imp_2", ImprovementDecision(version_id="run_2", note="Ship it."))
    assert not await store.improvements.decide(SCOPE, "imp_2", ImprovementDecision(version_id="run_3", note="No, this."))
    assert not await store.improvements.decide(SIBLING, "imp_2", ImprovementDecision(version_id="run_3", note="Elsewhere."))
    saved = await store.improvements.get(SCOPE, "imp_2")
    assert saved is not None and saved.decision == ImprovementDecision(version_id="run_2", note="Ship it.")


@pytest.mark.record_store
@pytest.mark.component
async def test_gradings_delivered_are_counted_across_one_improvement_s_versions_only(store: Store):
    await store.improvement_versions.insert(SCOPE, version("ver_1", gradings=[grading(), grading(60, check=2)]))
    await store.improvement_versions.insert(SCOPE, version("ver_2", gradings=[grading(70)]))
    await store.improvement_versions.insert(SCOPE, version("ver_3"))
    await store.improvement_versions.insert(SCOPE, version("ver_4", improvement_id="imp_other", gradings=[grading()]))
    assert [v.id for v in await store.improvement_versions.for_improvement(SCOPE, "imp_1")] == ["ver_1", "ver_2", "ver_3"]
    assert await store.improvement_versions.gradings_delivered(SCOPE, "imp_1") == 3
    assert await store.improvement_versions.gradings_delivered(SCOPE, "imp_none") == 0
    assert await store.improvement_versions.gradings_delivered(SIBLING, "imp_1") == 0
