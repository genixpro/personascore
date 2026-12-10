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

pytestmark = [pytest.mark.record_store, pytest.mark.component]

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
        created = await client.post(URL, json={"scorecard_revision_ids": ["card_1"]})
        assert created.status_code == 201
        run = created.json()
        assert run["id"].startswith("run_")
        assert (run["scoring_input"]["url"], run["scoring_input"]["viewport"], run["scorecard_revision_ids"]) == (
            "https://acme.example",
            "desktop",
            ["card_1"],
        )
        assert (run["job"]["state"], run["job"]["done"], run["job"]["total"]) == ("queued", 0, 2)
        (queued_summary,) = run["evaluation_summaries"]
        assert (queued_summary["revision_number"], queued_summary["score"]) == (1, None)
        assert "cards" not in run and "version" not in queued_summary
        assert len(queue.named(TASK)) == 1
        assert (await client.get(URL)).json() == [run]

        waiting = (await client.get(f"{URL}/{run['id']}")).json()
        assert (waiting["evidence"], waiting["evaluations"]) == (None, [])

        llm = _grader(store, (64, 67, 70))
        await execute_run(Workbench(store, files, llm, FakeCapturer(), Settings()), SCOPE, run["id"])
        done = (await client.get(f"{URL}/{run['id']}")).json()

    assert (done["job"]["state"], done["job"]["done"], done["job"]["error"]) == ("done", 2, None)
    assert [summary["score"] for summary in done["evaluation_summaries"]] == [67.0]
    assert (done["evidence"]["outcome"], done["evidence"]["page_count"]) == ("ok", 3)
    assert "pdf_path" not in done["evidence"], "where a file is kept is never sent to the browser"
    (evaluation,) = done["evaluations"]
    assert (evaluation["scorecard_revision_id"], evaluation["score"], evaluation["low"], evaluation["high"]) == (
        "card_1",
        67.0,
        64.0,
        70.0,
    )
    assert (evaluation["repeats"], evaluation["error"]) == (9, None)
    first = evaluation["criterion_results"][0]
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
        no_cards = await client.post(URL, json={"scorecard_revision_ids": ["card_1"]})
        await store.scorecards.insert(SCOPE, scorecard("card_1"))
        private = await client.post(
            URL,
            json={
                "scoring_input": {"kind": "web", "url": "http://127.0.0.1:8470/api/health"},
                "scorecard_revision_ids": ["card_1"],
            },
        )
        assert (await client.post(URL, json={"scorecard_revision_ids": ["card_1"]})).status_code == 201
        second = await client.post(URL, json={"scorecard_revision_ids": ["card_1"]})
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
            assert (await client.post(URL, json=bad | {"scorecard_revision_ids": ["card_1"]})).status_code == 422
    assert queue.tasks == []


async def test_another_user_cannot_start_list_or_open_the_project_s_runs(
    store: Store, files: LocalFileStore, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    async with api_client(store, monkeypatch) as client:
        run_id = (await client.post(URL, json={"scorecard_revision_ids": ["card_1"]})).json()["id"]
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
    sibling = Project(id="proj_sibling", workspace_id=project.workspace_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.workspace, sibling)
    await store.scorecards.insert(sibling.scope, scorecard("card_sibling", project_id=sibling.id))
    async with api_client(store, monkeypatch) as client:
        theirs = (
            await client.post(
                "/api/projects/proj_sibling/score-runs",
                json={
                    "scoring_input": {"kind": "web", "url": "https://sib.example"},
                    "scorecard_revision_ids": ["card_sibling"],
                },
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
        assert [c["scorecard_revision_id"] for c in (await client.get(cards)).json()] == [first["scorecard_revision_id"]]
        for name in ("Renamed", "Renamed again"):
            saved = await client.post(
                f"{cards}/{first['scorecard_id']}/revisions",
                json={"name": name, "base_scorecard_revision_id": first["scorecard_revision_id"]},
            )
            assert saved.status_code == 201, saved.text
            current = saved.json()
            run = (await client.post(URL, json={"scorecard_revision_ids": [current["scorecard_revision_id"]]})).json()
            llm = _grader(store, (60, 60, 60))
            await execute_run(Workbench(store, files, llm, FakeCapturer(), Settings()), SCOPE, run["id"])
            result = (await client.get(f"{URL}/{run['id']}")).json()["evaluations"][0]
            assert result["scorecard_revision_id"] == current["scorecard_revision_id"]
            assert result["criterion_results"][0]["weight"] == first["criteria"][0]["weight"]
            old = (await client.get(f"{cards}/{first['scorecard_revision_id']}")).json()
            assert old["current_revision_id"] == current["scorecard_revision_id"]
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
            *(
                client.post(
                    f"{cards}/{initial['scorecard_id']}/revisions",
                    json={"name": "Renamed", "base_scorecard_revision_id": initial["scorecard_revision_id"]},
                )
                for _ in range(2)
            )
        )
        assert sorted(r.status_code for r in edits) == [201, 409]
    assert await store.scorecards.count(SCOPE) == 2


async def test_scorecard_routes_hide_foreign_cards_and_personas(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """Membership and project boundaries apply to every list, read and revision."""
    cards = f"/api/projects/{PROJECT_ID}/scorecards"
    sibling = Project(id="proj_sibling", workspace_id=project.workspace_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.workspace, sibling)
    own = await ensure_card(
        store, SCOPE, await store.personas.insert(SCOPE, persona("per_1")), CardTemplate.first_impression
    )
    async with api_client(store, monkeypatch) as client:
        card = (await client.get(f"{cards}/{own.id}")).json()
        other = "/api/projects/proj_sibling/scorecards"
        assert (await client.get(other)).json() == []
        assert (await client.get(f"{other}/{card['scorecard_revision_id']}")).status_code == 404
        assert (
            await client.post(
                f"{other}/{card['scorecard_id']}/revisions",
                json={"name": "Renamed", "base_scorecard_revision_id": card["scorecard_revision_id"]},
            )
        ).status_code == 404
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.get(cards)).status_code == 404
        assert (await client.get(f"{cards}/{card['scorecard_revision_id']}")).status_code == 404
        assert (
            await client.post(
                f"{cards}/{card['scorecard_id']}/revisions",
                json={"name": "Renamed", "base_scorecard_revision_id": card["scorecard_revision_id"]},
            )
        ).status_code == 404


async def test_invalid_edits_cannot_change_the_current_rubric(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """Weights must be usable and every title and scale point written; a refused edit saves no revision."""
    from copy import deepcopy

    cards = f"/api/projects/{PROJECT_ID}/scorecards"
    own = await ensure_card(
        store, SCOPE, await store.personas.insert(SCOPE, persona("per_1")), CardTemplate.first_impression
    )
    async with api_client(store, monkeypatch) as client:
        card = (await client.get(f"{cards}/{own.id}")).json()
        for field, value in (("weight", 0), ("weight", 1e308), ("title", "   ")):
            criteria = deepcopy(card["criteria"])
            criteria[0][field] = value
            assert (
                await client.post(
                    f"{cards}/{card['scorecard_id']}/revisions",
                    json={"criteria": criteria, "base_scorecard_revision_id": card["scorecard_revision_id"]},
                )
            ).status_code == 422
        criteria = deepcopy(card["criteria"])
        criteria[0]["anchors"][0]["text"] = "   "
        assert (
            await client.post(
                f"{cards}/{card['scorecard_id']}/revisions",
                json={"criteria": criteria, "base_scorecard_revision_id": card["scorecard_revision_id"]},
            )
        ).status_code == 422
    assert await store.scorecards.count(SCOPE) == 1


async def test_a_run_pins_its_revision_and_history_filters_by_stable_scorecard_id(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """Use a stable scorecard ID to find runs pinned to any of its revisions."""
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.scorecards.insert(SCOPE, scorecard("card_1", scorecard_id="scl_a", revision_number=1))
    await store.scorecards.insert(SCOPE, scorecard("card_9", scorecard_id="scl_b", name="Pricing"))
    async with api_client(store, monkeypatch) as client:

        async def finished(body: dict[str, list[str]]) -> dict[str, Any]:
            """Start a run and mark its job done, since a project runs one score at a time."""
            run = (await client.post(URL, json=body)).json()
            await store.jobs.update(SCOPE, run["job"]["id"], JobPatch(state=JobState.done))
            return run

        first = await finished({"scorecard_revision_ids": ["card_1", "card_9"]})
        await store.scorecards.insert(SCOPE, scorecard("card_2", scorecard_id="scl_a", revision_number=2))
        second = await finished({"scorecard_revision_ids": ["card_2"]})
        other = await finished({"scorecard_revision_ids": ["card_9"]})
        assert first["scorecard_revision_ids"] == ["card_1", "card_9"]
        assert second["scorecard_revision_ids"] == ["card_2"]
        listed = await client.get(URL, params={"scorecard_id": "scl_a"})
        assert listed.status_code == 200
        assert [r["id"] for r in listed.json()] == [second["id"], first["id"]]
        assert [r["id"] for r in (await client.get(URL, params={"scorecard_id": "scl_b"})).json()] == [
            other["id"],
            first["id"],
        ]
        assert len((await client.get(URL)).json()) == 3
        assert (await client.get(URL, params={"scorecard_id": "scl_missing"})).status_code == 404
        assert (await client.get(URL, params={"scorecard_id": "card_1"})).status_code == 422


async def test_another_user_cannot_list_a_scorecard_s_runs(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.scorecards.insert(SCOPE, scorecard("card_1", scorecard_id="scl_a"))
    async with api_client(store, monkeypatch) as client:
        assert (await client.post(URL, json={"scorecard_revision_ids": ["card_1"]})).status_code == 201
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        theirs = await client.get(URL, params={"scorecard_id": "scl_a"})
        missing = await client.get("/api/projects/proj_missing/score-runs", params={"scorecard_id": "scl_a"})
    assert theirs.status_code == 404
    assert theirs.json() == missing.json()


async def test_hosted_url_run_passes_selected_phone_viewport_to_the_worker(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.scorecards.insert(SCOPE, scorecard("card_phone", criteria=template_criteria(CardTemplate.first_impression)))
    async with api_client(store, monkeypatch) as client:
        result = await client.post(
            URL,
            json={
                "scorecard_revision_ids": ["card_phone"],
                "scoring_input": {"kind": "web", "viewport": "phone"},
                "comparison_label": "hero",
            },
        )
        assert result.status_code == 201
        assert result.json()["scoring_input"]["viewport"] == "phone"
        saved = await store.score_runs.get(SCOPE, result.json()["id"])
        assert saved and saved.comparison_label == "hero"
