"""Public scorecard and score-run contracts with a project-scoped API key."""

import pytest

from personascore.conftest import PROJECT_ID, WORKSPACE_ID
from personascore.general.backend.api.client_testing import api_client
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, job, score_run, scorecard

pytestmark = [pytest.mark.record_store, pytest.mark.component]

PROJECT_URL = f"/api/v1/projects/{PROJECT_ID}"


async def test_library_lists_archived_scorecards_but_runnable_list_excludes_them(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    await store.scorecards.insert(SCOPE, scorecard("card_2", revision_number=2, name="Current rubric"))
    await store.scorecards.set_archived(SCOPE, "scl_1", True)
    async with api_client(store, monkeypatch) as client:
        issued = await client.post(
            f"/api/workspaces/{WORKSPACE_ID}/api-keys", json={"name": "Reader", "project_id": PROJECT_ID}
        )
        assert issued.status_code == 201, issued.text
        headers = {"Authorization": "Bearer " + issued.json()["secret"]}
        library = await client.get(f"{PROJECT_URL}/scorecards", headers=headers)
        assert library.status_code == 200
        (entry,) = library.json()
        assert entry["name"] == "Current rubric" and entry["archived"] is True
        assert entry["current_revision_id"] == f"{entry['scorecard_id']}@2"
        runnable = await client.get(f"{PROJECT_URL}/runnable-scorecard-revisions", headers=headers)
        assert runnable.status_code == 200 and runnable.json() == []


async def test_score_run_pagination_accepts_its_own_cursor_and_rejects_a_foreign_namespace(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.sids.ensure_indexes()
    for suffix in ("1", "2"):
        await store.jobs.insert(SCOPE, job(f"job_{suffix}", target_id=f"run_{suffix}"))
        await store.score_runs.insert(SCOPE, score_run(f"run_{suffix}", job_id=f"job_{suffix}"))
    async with api_client(store, monkeypatch) as client:
        issued = await client.post(
            f"/api/workspaces/{WORKSPACE_ID}/api-keys", json={"name": "Reader", "project_id": PROJECT_ID}
        )
        assert issued.status_code == 201, issued.text
        headers = {"Authorization": "Bearer " + issued.json()["secret"]}
        url = f"{PROJECT_URL}/score-runs"
        start = await client.get(url, params={"limit": 1}, headers=headers)
        assert start.status_code == 200
        page = start.json()
        end = await client.get(url, params={"cursor": page["next_cursor"]}, headers=headers)
        assert end.status_code == 200 and end.json()["next_cursor"] is None
        assert len(page["items"]) == len(end.json()["items"]) == 1
        assert page["items"][0]["id"] != end.json()["items"][0]["id"]
        refused = await client.get(url, params={"cursor": "scorecard:first-impression"}, headers=headers)
        assert refused.status_code == 422
