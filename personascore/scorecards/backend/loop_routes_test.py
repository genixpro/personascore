"""An improvement is a deliberate project decision anchored to two scored versions of one page."""

from datetime import UTC, datetime

import pytest

from personascore.conftest import PROJECT_ID
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, job, run_card, score_run

pytestmark = [pytest.mark.component, pytest.mark.record_store]
URL = f"/api/projects/{PROJECT_ID}/improvement-loops"


async def test_a_team_can_reopen_its_goal_and_record_one_decision(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """A saved baseline and the later decision are visible to subsequent visits."""
    await store.jobs.insert(SCOPE, job(state="done"))
    for day, key in enumerate(["run_before", "run_after"], start=1):
        await store.score_runs.insert(
            SCOPE, score_run(key, created_at=datetime(2026, 1, day, tzinfo=UTC), cards=[run_card("card_1", score=62)])
        )
    async with api_client(store, monkeypatch) as client:
        goal = {"goal": "Clarify pricing", "baseline_run_id": "run_before"}
        first = await client.post(URL, json=goal)
        assert first.status_code == 201, first.text
        loop = first.json()
        assert (await client.get(URL)).json() == [loop]
        close = f"{URL}/{loop['id']}/decision"
        for invalid in ["run_before", "run_missing"]:
            assert (await client.post(close, json={"comparison_run_id": invalid, "note": "Keep it"})).status_code == 409
        decision = {"comparison_run_id": "run_after", "note": "Keep the new pricing table"}
        assert (await client.post(close, json=decision)).status_code == 200
        assert (await client.get(URL)).json()[0]["decision"] == decision
        assert (await client.post(close, json=decision)).status_code == 409


async def test_loop_routes_hide_another_organizations_project(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """Every loop entry point inherits the project's membership check."""
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.get(URL)).status_code == 404
        assert (await client.post(URL, json={"goal": "Goal", "baseline_run_id": "run_before"})).status_code == 404
        response = await client.post(f"{URL}/loop_hidden/decision", json={"comparison_run_id": "run_after", "note": "Keep"})
        assert response.status_code == 404


async def test_missing_baselines_and_loops_cannot_create_an_orphan_decision(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """Only usable evidence in the current project can be saved as improvement work."""
    async with api_client(store, monkeypatch) as client:
        refused = await client.post(URL, json={"goal": "Clarify pricing", "baseline_run_id": "run_missing"})
        assert refused.status_code == 409
        missing = await client.post(f"{URL}/loop_missing/decision", json={"comparison_run_id": "run_after", "note": "Keep"})
        assert missing.status_code == 404
        assert (await client.get(URL)).json() == []
