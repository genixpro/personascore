"""You revise: an improvement started from a score, whose versions are every later comparable score, decided once."""

from datetime import UTC, datetime

import pytest

from personascore.conftest import PROJECT_ID
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, ai_improvement, job, run_card, score_run

pytestmark = [pytest.mark.component, pytest.mark.record_store]
URL = f"/api/projects/{PROJECT_ID}/improvements"


async def _scores(store: Store, *scores: tuple[str, int, int]) -> None:
    """Completed single-card scores of one page, each `(id, day, score)`."""
    await store.jobs.insert(SCOPE, job(state="done"))
    for key, day, value in scores:
        await store.score_runs.insert(
            SCOPE, score_run(key, created_at=datetime(2026, 1, day, tzinfo=UTC), cards=[run_card("card_1", score=value)])
        )


async def test_every_later_score_of_the_page_is_a_version_and_one_decision_is_recorded(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await _scores(store, ("run_start", 1, 40), ("run_second", 2, 55), ("run_third", 3, 71))
    async with api_client(store, monkeypatch) as client:
        first = await client.post(URL, json={"name": "Clarify pricing", "starting_version_id": "run_start"})
        assert first.status_code == 201, first.text
        made = first.json()
        assert made["mode"] == "human" and made["ai"] is None and made["scorecards"][0]["scorecard_revision_id"] == "card_1"
        assert (made["starting_score"], made["best_version_id"], made["best_score"], made["version_count"]) == (
            40,
            "run_third",
            71,
            2,
        )
        assert [i["id"] for i in (await client.get(URL)).json()] == [made["id"]]

        detail = (await client.get(f"{URL}/{made['id']}")).json()
        assert [(v["id"], v["origin"]) for v in detail["versions"]] == [
            ("run_third", "revised"),
            ("run_second", "revised"),
            ("run_start", "starting"),
        ]

        decide = f"{URL}/{made['id']}/decision"
        for invalid in ["run_start", "run_missing"]:
            assert (await client.post(decide, json={"version_id": invalid, "note": "Keep it"})).status_code == 409
        decision = {"version_id": "run_second", "note": "The table reads better than the chart."}
        assert (await client.post(decide, json=decision)).status_code == 200
        assert (await client.get(URL)).json()[0]["decision"] == decision
        assert (await client.post(decide, json=decision)).status_code == 409


async def test_both_kinds_are_listed_together(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    await _scores(store, ("run_start", 1, 40))
    await store.improvements.insert(SCOPE, ai_improvement("imp_ai"))
    async with api_client(store, monkeypatch) as client:
        await client.post(URL, json={"name": "Clarify pricing", "starting_version_id": "run_start"})
        listed = (await client.get(URL)).json()
    assert sorted(i["mode"] for i in listed) == ["ai", "human"]


async def test_improvement_routes_hide_another_organizations_project(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.get(URL)).status_code == 404
        assert (await client.post(URL, json={"name": "Goal", "starting_version_id": "run_start"})).status_code == 404
        response = await client.post(f"{URL}/imp_hidden/decision", json={"version_id": "run_after", "note": "Keep"})
        assert response.status_code == 404


async def test_a_missing_starting_score_or_improvement_cannot_create_an_orphan_decision(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        refused = await client.post(URL, json={"name": "Clarify pricing", "starting_version_id": "run_missing"})
        assert refused.status_code == 409
        missing = await client.post(f"{URL}/imp_missing/decision", json={"version_id": "run_after", "note": "Keep"})
        assert missing.status_code == 404
        assert (await client.get(URL)).json() == []
