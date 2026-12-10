"""The scoring API over HTTP: starting a run, the list, one run's progress and results, refusals, and tenancy.

The job itself is run here through `execute_run` with a fake capturer and a scripted model (runs_test.py tests it
in depth); these tests are about what the routes accept, send back and protect.
"""

from __future__ import annotations

from typing import Any

import pytest

from personascore.conftest import PROJECT_ID
from personascore.general.backend import work
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import LocalFileStore, Store
from personascore.general.backend.store.jobs import JobPatch
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, persona, scorecard
from personascore.ontology.backend.enums import CardTemplate, JobState
from personascore.scorecards.backend.grading import Finding
from personascore.scorecards.backend.grading_testing import replying_with_findings
from personascore.scorecards.backend.runs import TASK, Workbench, execute_run
from personascore.scorecards.backend.templates import ensure_card, template_criteria
from personascore.sites.backend.capture_testing import FakeCapturer

pytestmark = [pytest.mark.mongo, pytest.mark.component]

URL = f"/api/projects/{PROJECT_ID}/score-runs"
CRITERIA = [c.id for c in template_criteria(CardTemplate.first_impression)]


def _grader(store: Store, scores: tuple[int, int, int]) -> LlmRun:
    return replying_with_findings(
        [Finding(criterion=c, score=0, page=2, evidence=f"Seen for {c}.", improvement=f"Improve {c}.") for c in CRITERIA],
        store=store,
        scores_by_slot=scores,
    )


async def test_a_run_is_started_listed_and_shows_its_results_once_the_job_has_run(
    store: Store, files: LocalFileStore, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.scorecards.insert(SCOPE, scorecard("card_1", criteria=template_criteria(CardTemplate.first_impression)))
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(URL)).json() == []
        created = await client.post(URL, json={"scorecard_ids": ["card_1"]})
        assert created.status_code == 201
        run = created.json()
        assert run["id"].startswith("run_")
        assert (run["url"], run["viewport"], run["scorecard_ids"]) == ("https://acme.example", "desktop", ["card_1"])
        assert (run["job"]["state"], run["job"]["done"], run["job"]["total"]) == ("queued", 0, 2)
        assert len(queue.named(TASK)) == 1
        assert (await client.get(URL)).json() == [run]

        waiting = (await client.get(f"{URL}/{run['id']}")).json()
        assert (waiting["capture"], waiting["evaluations"]) == (None, [])

        llm = _grader(store, (64, 67, 70))
        await execute_run(Workbench(store, files, llm, FakeCapturer(), Settings()), SCOPE, run["id"])
        done = (await client.get(f"{URL}/{run['id']}")).json()

    assert (done["job"]["state"], done["job"]["done"], done["job"]["error"]) == ("done", 2, None)
    assert [card["score"] for card in done["cards"]] == [67.0]
    assert (done["capture"]["outcome"], done["capture"]["frames"]) == ("ok", 3)
    assert "pdf_path" not in done["capture"], "where a file is kept is never sent to the browser"
    (evaluation,) = done["evaluations"]
    assert (evaluation["card_id"], evaluation["total"], evaluation["low"], evaluation["high"]) == (
        "card_1",
        67.0,
        64.0,
        70.0,
    )
    assert (evaluation["repeats"], evaluation["error"]) == (9, None)
    first = evaluation["criteria"][0]
    assert (first["criterion_id"], first["score"], first["low"], first["high"], first["page"]) == (
        "relevance",
        67.0,
        64.0,
        70.0,
        2,
    )
    assert first["evidence"] == "Seen for relevance." and first["improvement"] == "Improve relevance."


async def test_a_run_that_cannot_start_is_a_409_that_says_why(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        no_cards = await client.post(URL, json={"scorecard_ids": ["card_1"]})
        await store.scorecards.insert(SCOPE, scorecard("card_1"))
        private = await client.post(URL, json={"url": "http://127.0.0.1:8470/api/health", "scorecard_ids": ["card_1"]})
        assert (await client.post(URL, json={"scorecard_ids": ["card_1"]})).status_code == 201
        second = await client.post(URL, json={"scorecard_ids": ["card_1"]})
    assert no_cards.status_code == 409 and "unavailable" in no_cards.json()["detail"]
    assert private.status_code == 409
    assert (second.status_code, second.json()) == (409, {"detail": "A scoring run is already under way for this project."})
    assert len(queue.named(TASK)) == 1


async def test_an_address_that_is_not_a_web_address_is_refused_with_422(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    async with api_client(store, monkeypatch) as client:
        for bad in ({"url": "javascript:alert(1)"}, {"url": "file:///etc/passwd"}, {"url": "https://a.example", "x": 1}):
            assert (await client.post(URL, json=bad | {"scorecard_ids": ["card_1"]})).status_code == 422
    assert queue.tasks == []


async def test_another_user_cannot_start_list_or_open_the_project_s_runs(
    store: Store, files: LocalFileStore, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    async with api_client(store, monkeypatch) as client:
        run_id = (await client.post(URL, json={"scorecard_ids": ["card_1"]})).json()["id"]
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        listed = await client.get(URL)
        opened = await client.get(f"{URL}/{run_id}")
        started = await client.post(URL, json={"url": "https://planted.example"})
        missing = await client.get("/api/projects/proj_missing/score-runs")
    assert (listed.status_code, opened.status_code, started.status_code) == (404, 404, 404)
    assert listed.json() == missing.json()
    assert await store.score_runs.count(SCOPE) == 1
    assert len(queue.named(TASK)) == 1


async def test_a_run_of_another_project_cannot_be_opened_through_this_one(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    sibling = Project(id="proj_sibling", org_id=project.org_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.org, sibling)
    await store.scorecards.insert(sibling.scope, scorecard("card_sibling", project_id=sibling.id))
    async with api_client(store, monkeypatch) as client:
        theirs = (
            await client.post(
                "/api/projects/proj_sibling/score-runs",
                json={"url": "https://sib.example", "scorecard_ids": ["card_sibling"]},
            )
        ).json()
        assert (await client.get(f"{URL}/{theirs['id']}")).status_code == 404
        assert (await client.get(f"{URL}/run_missing")).status_code == 404
        assert (await client.get(URL)).json() == []


async def test_renamed_scorecards_preserve_the_graded_version_and_pin_the_next_run(
    store: Store, files: LocalFileStore, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """Follow a card through two grades and two renames using the same endpoints as the screens."""
    cards = f"/api/projects/{PROJECT_ID}/scorecards"
    who = await store.personas.insert(SCOPE, persona("per_1"))
    async with api_client(store, monkeypatch) as client:
        listed = await client.get(cards)
        assert (listed.status_code, listed.json()) == (200, [])
        # The persona's own card, as its first run would make it.
        own = await ensure_card(store, SCOPE, who, CardTemplate.first_impression)
        first = (await client.get(f"{cards}/{own.id}")).json()
        assert [c["id"] for c in (await client.get(cards)).json()] == [first["id"]]
        for name in ("Renamed", "Renamed again"):
            saved = await client.post(f"{cards}/{first['id']}/versions", json={"name": name})
            assert saved.status_code == 201, saved.text
            current = saved.json()
            run = (await client.post(URL, json={"scorecard_ids": [current["id"]]})).json()
            llm = _grader(store, (60, 60, 60))
            await execute_run(Workbench(store, files, llm, FakeCapturer(), Settings()), SCOPE, run["id"])
            result = (await client.get(f"{URL}/{run['id']}")).json()["evaluations"][0]
            assert result["card_id"] == current["id"]
            assert result["criteria"][0]["weight"] == first["criteria"][0]["weight"]
            old = (await client.get(f"{cards}/{first['id']}")).json()
            assert old["current_id"] == current["id"]
            assert old["name"] == first["name"] and current["name"] == name
            first = current


async def test_racing_opens_and_edits_choose_one_current_revision(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """Two concurrent editors get exactly one accepted next revision."""
    import asyncio

    cards = f"/api/projects/{PROJECT_ID}/scorecards"
    own = await ensure_card(
        store, SCOPE, await store.personas.insert(SCOPE, persona("per_1")), CardTemplate.first_impression
    )
    async with api_client(store, monkeypatch) as client:
        initial = (await client.get(f"{cards}/{own.id}")).json()
        edits = await asyncio.gather(
            *(client.post(f"{cards}/{initial['id']}/versions", json={"name": "Renamed"}) for _ in range(2))
        )
        assert sorted(r.status_code for r in edits) == [201, 409]
    assert await store.scorecards.count(SCOPE) == 2


async def test_scorecard_routes_hide_foreign_cards_and_personas(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """Membership and project boundaries apply to every list, read and revision."""
    cards = f"/api/projects/{PROJECT_ID}/scorecards"
    sibling = Project(id="proj_sibling", org_id=project.org_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.org, sibling)
    own = await ensure_card(
        store, SCOPE, await store.personas.insert(SCOPE, persona("per_1")), CardTemplate.first_impression
    )
    async with api_client(store, monkeypatch) as client:
        card = (await client.get(f"{cards}/{own.id}")).json()
        other = "/api/projects/proj_sibling/scorecards"
        assert (await client.get(other)).json() == []
        assert (await client.get(f"{other}/{card['id']}")).status_code == 404
        assert (await client.post(f"{other}/{card['id']}/versions", json={"name": "Renamed"})).status_code == 404
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.get(cards)).status_code == 404
        assert (await client.get(f"{cards}/{card['id']}")).status_code == 404
        assert (await client.post(f"{cards}/{card['id']}/versions", json={"name": "Renamed"})).status_code == 404


async def test_invalid_edits_cannot_change_the_current_rubric(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """Weights must be usable and every question and scale point written; a refused edit saves no revision."""
    from copy import deepcopy

    cards = f"/api/projects/{PROJECT_ID}/scorecards"
    own = await ensure_card(
        store, SCOPE, await store.personas.insert(SCOPE, persona("per_1")), CardTemplate.first_impression
    )
    async with api_client(store, monkeypatch) as client:
        card = (await client.get(f"{cards}/{own.id}")).json()
        for field, value in (("weight", 0), ("weight", 1e308), ("question", "   ")):
            criteria = deepcopy(card["criteria"])
            criteria[0][field] = value
            assert (await client.post(f"{cards}/{card['id']}/versions", json={"criteria": criteria})).status_code == 422
        criteria = deepcopy(card["criteria"])
        criteria[0]["anchors"][0]["text"] = "   "
        assert (await client.post(f"{cards}/{card['id']}/versions", json={"criteria": criteria})).status_code == 422
    assert await store.scorecards.count(SCOPE) == 1


async def test_a_run_names_its_scorecard_revision_and_the_list_filters_by_any_revision_of_the_card(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """History follows the card across edits: a run pins a revision, and every revision of the lineage finds it."""
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.scorecards.insert(SCOPE, scorecard("card_1", lineage="scl_a", version=1))
    await store.scorecards.insert(SCOPE, scorecard("card_9", lineage="scl_b", name="Pricing"))
    async with api_client(store, monkeypatch) as client:

        async def finished(body: dict[str, list[str]]) -> dict[str, Any]:
            """Start a run and mark its job done, since a project runs one score at a time."""
            run = (await client.post(URL, json=body)).json()
            await store.jobs.update(SCOPE, run["job"]["id"], JobPatch(state=JobState.done))
            return run

        first = await finished({"scorecard_ids": ["card_1", "card_9"]})
        await store.scorecards.insert(SCOPE, scorecard("card_2", lineage="scl_a", version=2))
        second = await finished({"scorecard_ids": ["card_2"]})
        other = await finished({"scorecard_ids": ["card_9"]})
        assert first["scorecard_ids"] == ["card_1", "card_9"]
        assert second["scorecard_ids"] == ["card_2"]
        for card in ("card_1", "card_2"):
            listed = await client.get(URL, params={"scorecard": card})
            assert listed.status_code == 200
            assert [r["id"] for r in listed.json()] == [second["id"], first["id"]]
        assert [r["id"] for r in (await client.get(URL, params={"scorecard": "card_9"})).json()] == [
            other["id"],
            first["id"],
        ]
        assert len((await client.get(URL)).json()) == 3
        assert (await client.get(URL, params={"scorecard": "card_missing"})).status_code == 404


async def test_another_user_cannot_list_a_scorecard_s_runs(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    async with api_client(store, monkeypatch) as client:
        assert (await client.post(URL, json={"scorecard_ids": ["card_1"]})).status_code == 201
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        theirs = await client.get(URL, params={"scorecard": "card_1"})
        missing = await client.get("/api/projects/proj_missing/score-runs", params={"scorecard": "card_1"})
    assert theirs.status_code == 404
    assert theirs.json() == missing.json()


async def test_hosted_url_run_passes_selected_phone_viewport_to_the_worker(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.scorecards.insert(SCOPE, scorecard("card_phone", criteria=template_criteria(CardTemplate.first_impression)))
    async with api_client(store, monkeypatch) as client:
        result = await client.post(URL, json={"scorecard_ids": ["card_phone"], "viewport": "phone", "subject": "hero"})
        assert result.status_code == 201
        assert result.json()["viewport"] == "phone"
        saved = await store.score_runs.get(SCOPE, result.json()["id"])
        assert saved and saved.subject == "hero"
