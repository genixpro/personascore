"""The standalone scorecard API: creating, listing, reading, revising and archiving cards, and drafting questions.

Editing a persona's own card and the scoring runs it feeds are tested in routes_test.py.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from pydantic_ai.messages import UserPromptPart

from personascore.conftest import PROJECT_ID
from personascore.general.backend import work
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.llm_testing import replying
from personascore.general.backend.store import Store
from personascore.general.backend.store.jobs import JobPatch
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.scorecards import CALIBRATED_SCORES, CalibrationAttempt
from personascore.general.backend.store.store_testing import (
    SCOPE,
    TINY_WEBP,
    committee,
    evaluation,
    persona,
    run_card,
    score_run,
    scorecard,
    scorecard_avatar,
)
from personascore.ontology.backend.enums import JobState
from personascore.ontology.backend.scope import ProjectScope
from personascore.personas.backend.editorial import seed_directory
from personascore.scorecards.backend import drafts
from personascore.scorecards.backend.drafts import (
    DraftRequest,
    ProposedAnchor,
    ProposedCard,
    ProposedCriterion,
    execute_draft,
)

pytestmark = [pytest.mark.mongo, pytest.mark.component]

CARDS = f"/api/projects/{PROJECT_ID}/scorecards"
RUNS = f"/api/projects/{PROJECT_ID}/score-runs"


def _criterion(criterion_id: str = "clarity", question: str = "Is the price plain?") -> dict[str, Any]:
    return {
        "id": criterion_id,
        "question": question,
        "weight": 1,
        "anchors": [{"score": 0, "text": "Hidden."}, {"score": 50, "text": "Findable."}, {"score": 100, "text": "Upfront."}],
    }


def _new(request_id: str = "req-1", **fields: Any) -> dict[str, Any]:
    """The wizard uses a reviewed template without sending rubric data."""
    body: dict[str, Any] = {
        "request_id": request_id,
        "origin": "template",
        "name": "Pricing clarity",
        "description": "Can a visitor tell what it costs?",
        "source": {"kind": "none"},
        "template": "first_impression",
    }
    return body | fields


async def _create(client: httpx.AsyncClient, **fields: Any) -> dict[str, Any]:
    created = await client.post(CARDS, json=_new(**fields))
    assert created.status_code == 201, created.text
    return created.json()


async def test_a_card_created_on_its_own_opens_in_the_library_with_its_judges(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1", name="Head of Product"))
    await store.personas.insert(SCOPE, persona("per_2", name="Finance lead"))
    committee = {"kind": "personas", "persona_ids": ["per_2", "per_1"]}
    async with api_client(store, monkeypatch) as client:
        card = await _create(client, source=committee, name="Buying committee")
        assert (card["name"], card["version"], card["origin"], card["current_id"]) == (
            "Buying committee",
            1,
            "template",
            card["id"],
        )
        assert [j["name"] for j in card["source_personas"]] == ["Finance lead", "Head of Product"]
        listed = (await client.get(CARDS)).json()
        judged_by = committee | {
            "committee_id": None,
            "persona_refs": [{"kind": "project", "persona_id": pid} for pid in committee["persona_ids"]],
        }
        assert [(c["id"], c["criteria_count"], c["source"]) for c in listed] == [(card["id"], 5, judged_by)]
        assert (await client.get(f"{CARDS}/{card['id']}")).json() == card


async def test_creating_with_one_request_id_twice_makes_one_card(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """A retried submit from the wizard must not leave a duplicate in the library."""
    async with api_client(store, monkeypatch) as client:
        first, again = await _create(client), await _create(client)
        assert first["id"] == again["id"]
        assert len((await client.get(CARDS)).json()) == 1


async def test_a_persona_s_cards_are_those_it_judges(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.personas.insert(SCOPE, persona("per_2"))
    async with api_client(store, monkeypatch) as client:
        await _create(client, request_id="a", source={"kind": "none"})
        mine = await _create(client, request_id="b", source={"kind": "personas", "persona_ids": ["per_1"]})
        await _create(client, request_id="c", source={"kind": "personas", "persona_ids": ["per_2"]})
        await _create(client, request_id="d")
        found = (await client.get(CARDS, params={"persona": "per_1"})).json()
        assert [c["id"] for c in found] == [mine["id"]]


async def test_a_card_must_be_judged_by_personas_of_this_project_and_be_usable(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        stranger = {"kind": "personas", "persona_ids": ["per_elsewhere"]}
        refused = await client.post(CARDS, json=_new(source=stranger))
        assert refused.status_code == 422 and "not in this project" in refused.text
        broken_bodies: list[dict[str, Any]] = [
            {"name": "  "},
            {"template": None},
            {"criteria": []},
            {"criteria": [_criterion("a"), _criterion("a")]},
            {"criteria": [_criterion() | {"weight": 1e308}]},
            {"criteria": [_criterion() | {"anchors": [{"score": 0, "text": " "}, {"score": 100, "text": "Yes."}]}]},
            {"origin": "migrated"},
            {"source": {"kind": "panel", "persona_ids": ["per_1"]}},
        ]
        for broken in broken_bodies:
            assert (await client.post(CARDS, json=_new(**broken))).status_code == 422, broken
        assert (await client.get(CARDS)).json() == []


async def test_renaming_keeps_the_rubric_and_old_links_keep_their_revision(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    async with api_client(store, monkeypatch) as client:
        card = await _create(client)
        edit = {"name": "Pricing for buyers"}
        refused = await client.post(f"{CARDS}/{card['id']}/versions", json={**edit, "criteria": [_criterion()]})
        assert refused.status_code == 422
        saved = await client.post(f"{CARDS}/{card['id']}/versions", json=edit)
        assert saved.status_code == 201, saved.text
        newer = saved.json()
        assert (newer["version"], newer["name"], newer["lineage"]) == (2, "Pricing for buyers", card["lineage"])
        assert newer["criteria"] == card["criteria"]
        old = (await client.get(f"{CARDS}/{card['id']}")).json()
        assert (old["name"], old["current_id"], len(old["criteria"])) == ("Pricing clarity", newer["id"], 5)
        stale = await client.post(f"{CARDS}/{card['id']}/versions", json=edit)
        assert stale.status_code == 409
        stale_start = await client.post(
            f"{CARDS}/drafts",
            json={
                "request_id": "stale",
                "name": "Buyer",
                "description": "Assess price.",
                "source": {"kind": "none"},
                "base_id": card["id"],
            },
        )
        assert stale_start.status_code == 409


async def test_an_archived_card_leaves_the_library_and_can_be_restored(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        card = await _create(client)
        archived = (await client.post(f"{CARDS}/{card['id']}/archive", json={"archived": True})).json()
        assert (archived["archived"], archived["version"]) == (True, 2)
        assert (await client.get(CARDS)).json() == []
        assert (await client.post(RUNS, json={"scorecard_ids": [archived["id"]]})).status_code == 409
        restored = (await client.post(f"{CARDS}/{archived['id']}/archive", json={"archived": False})).json()
        assert [c["id"] for c in (await client.get(CARDS)).json()] == [restored["id"]]


async def test_the_templates_a_card_can_start_from_are_listed(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        (first_impression,) = (await client.get(f"{CARDS}/templates")).json()
        assert (first_impression["template"], first_impression["name"]) == ("first_impression", "First impression")
        assert first_impression["criteria"][0]["id"] == "relevance"


async def test_a_run_can_be_started_with_a_chosen_card(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    async with api_client(store, monkeypatch) as client:
        card = await _create(client)
        started = await client.post(RUNS, json={"scorecard_ids": [card["id"]]})
        assert started.status_code == 201, started.text
        assert started.json()["scorecard_ids"] == [card["id"]]
        assert started.json()["passing_score"] == 50


async def test_cards_of_another_project_or_organization_cannot_be_reached(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    sibling = Project(id="proj_sibling", org_id=project.org_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.org, sibling)
    other = "/api/projects/proj_sibling/scorecards"
    async with api_client(store, monkeypatch) as client:
        card = await _create(client)
        assert (await client.get(f"{other}/{card['id']}")).status_code == 404
        assert (await client.post(f"{other}/{card['id']}/archive", json={"archived": True})).status_code == 404
        edit = {"name": "Renamed"}
        assert (await client.post(f"{other}/{card['id']}/versions", json=edit)).status_code == 404
        assert (await client.post(f"{other}/{card['id']}/avatar")).status_code == 404
        assert (
            await client.post("/api/projects/proj_sibling/score-runs", json={"scorecard_ids": [card["id"]]})
        ).status_code == 409
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.get(CARDS)).status_code == 404
        assert (await client.get(f"{CARDS}/templates")).status_code == 404
        assert (await client.post(CARDS, json=_new(request_id="x"))).status_code == 404
        assert (await client.get(f"{CARDS}/{card['id']}")).status_code == 404
        assert (await client.post(f"{CARDS}/{card['id']}/archive", json={"archived": True})).status_code == 404
        assert (await client.post(f"{CARDS}/{card['id']}/avatar")).status_code == 404


async def test_a_described_card_s_questions_are_proposed_by_a_job_the_wizard_follows(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, queue: work.MemoryQueue
):
    asking = {"request_id": "req-1", "name": "Pricing", "description": "Is it plain?", "source": {"kind": "none"}}
    async with api_client(store, monkeypatch) as client:
        started = await client.post(f"{CARDS}/drafts", json=asking)
        assert started.status_code == 201, started.text
        job = started.json()
        waiting = (await client.get(f"{CARDS}/drafts/{job['id']}")).json()
        assert (waiting["job"]["state"], waiting["criteria"]) == ("queued", None)
        assert (await client.post(f"{CARDS}/drafts", json=asking)).status_code == 409

        async def assess(llm, model, criteria, context, number, *, cache):
            return CalibrationAttempt(round=number, score=80)

        monkeypatch.setattr(drafts, "assess", assess)
        llm, _ = replying(
            ProposedCard(
                criteria=[
                    ProposedCriterion(
                        question="Price visibility",
                        anchors=[ProposedAnchor(score=score, text=f"At {score}.") for score in CALIBRATED_SCORES],
                    )
                ]
            ),
            store=store,
        )
        await execute_draft(store, llm, Settings(), SCOPE, job["id"], request=DraftRequest.model_validate(asking))
        done = (await client.get(f"{CARDS}/drafts/{job['id']}")).json()
        assert (done["job"]["state"], [c["id"] for c in done["criteria"]]) == ("done", ["price_visibility"])

        body = asking | {"origin": "described", "draft_job_id": job["id"]}
        refused = await client.post(CARDS, json=body | {"description": "Different requirements"})
        assert refused.status_code == 422
        created = await client.post(CARDS, json=body)
        assert created.status_code == 201 and created.json()["criteria"] == done["criteria"]
        assert "calibration" not in created.json()
        base = created.json()
        regeneration = asking | {"request_id": "regenerate-1", "base_id": base["id"], "name": "New pricing rubric"}
        queued = await client.post(f"{CARDS}/drafts", json=regeneration)
        regen_job = queued.json()["id"]
        llm, _ = replying(
            ProposedCard(
                criteria=[
                    ProposedCriterion(
                        id="details",
                        question="Fee disclosure",
                        anchors=[ProposedAnchor(score=score, text=f"At {score}.") for score in CALIBRATED_SCORES],
                    )
                ]
            ),
            store=store,
        )
        await execute_draft(store, llm, Settings(), SCOPE, regen_job, request=DraftRequest.model_validate(regeneration))
        revised = await client.post(f"{CARDS}/{base['id']}/versions", json={"draft_job_id": regen_job})
        assert revised.status_code == 201 and revised.json()["criteria"][0]["id"] == "details"
        assert (await client.post(f"{CARDS}/{base['id']}/versions", json={"draft_job_id": regen_job})).status_code == 409

        stranger = asking | {"request_id": "req-2", "source": {"kind": "personas", "persona_ids": ["per_x"]}}
        assert (await client.post(f"{CARDS}/drafts", json=stranger)).status_code == 422
        assert (await client.get(f"{CARDS}/drafts/job_missing")).status_code == 404
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.post(f"{CARDS}/drafts", json=asking | {"request_id": "req-4"})).status_code == 404
        assert (await client.get(f"{CARDS}/drafts/{job['id']}")).status_code == 404


async def test_rubric_and_purpose_cannot_be_changed_directly(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        card = await _create(client)
        versions = f"{CARDS}/{card['id']}/versions"
        assert (await client.post(versions, json={})).status_code == 422
        blank = [_criterion() | {"question": "  "}]
        assert (await client.post(versions, json={"criteria": blank})).status_code == 422
        twice = [_criterion("a"), _criterion("a")]
        assert (await client.post(versions, json={"criteria": twice})).status_code == 422
        cleared = await client.post(versions, json={"description": "", "criteria": card["criteria"]})
        assert cleared.status_code == 422


async def test_archiving_needs_the_current_revision_and_repeating_it_changes_nothing(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        card = await _create(client)
        unchanged = (await client.post(f"{CARDS}/{card['id']}/archive", json={"archived": False})).json()
        assert unchanged["version"] == 1
        await client.post(f"{CARDS}/{card['id']}/versions", json={"name": "Renamed"})
        stale = await client.post(f"{CARDS}/{card['id']}/archive", json={"archived": True})
        assert stale.status_code == 409


async def test_a_card_judged_by_a_saved_committee_lists_its_members_and_the_committee_s_name(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1", name="Head of Product"))
    await store.personas.insert(SCOPE, persona("per_2", name="Finance lead"))
    await store.committees.insert(SCOPE, committee())
    async with api_client(store, monkeypatch) as client:
        card = await _create(client, source={"kind": "committee", "committee_id": "com_1"})
        assert card["source"] == {"kind": "committee", "persona_ids": [], "persona_refs": [], "committee_id": "com_1"}
        assert (card["committee_name"], [j["name"] for j in card["source_personas"]]) == (
            "Procurement",
            ["Head of Product", "Finance lead"],
        )
        found = (await client.get(CARDS, params={"persona": "per_2"})).json()
        assert [c["id"] for c in found] == [card["id"]], "a member's profile lists the cards its committees judge"


async def test_a_committee_card_needs_a_committee_of_this_project_with_members(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.committees.insert(SCOPE, committee())
    await store.committees.insert(SCOPE, committee("com_empty", members=[]))
    chosen = {"kind": "committee", "committee_id": "com_1"}
    async with api_client(store, monkeypatch) as client:
        assert (await client.post(CARDS, json=_new(request_id="chosen", source=chosen))).status_code == 201
        for source in (
            {"kind": "committee", "committee_id": "com_elsewhere"},
            {"kind": "committee", "committee_id": "com_empty"},
            {"kind": "committee"},
            {"kind": "personas", "persona_ids": ["per_1"], "committee_id": "com_1"},
        ):
            refused = await client.post(CARDS, json=_new(source=source))
            assert refused.status_code == 422, source
        listed = (await client.get(CARDS)).json()
        assert [c["source"]["committee_id"] for c in listed] == ["com_1"], "a refused card is not stored"


async def test_the_library_shows_each_card_s_latest_score_across_its_revisions(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """A card's latest score follows it through an edit; a card never scored, or only still running, has none."""

    def at(day: int) -> datetime:
        return datetime(2026, 3, day, 12, tzinfo=UTC)

    await store.scorecards.insert(SCOPE, scorecard("card_1", lineage="scl_a", version=1, created_at=at(1)))
    await store.scorecards.insert(SCOPE, scorecard("card_2", lineage="scl_a", version=2, created_at=at(4)))
    await store.scorecards.insert(SCOPE, scorecard("card_9", lineage="scl_b", name="Pricing", created_at=at(2)))
    await store.evaluations.insert(SCOPE, evaluation(run_id="run_new", repeat_totals=[70, 72, 74]))
    scored = run_card("card_1", evaluation_id="eval_1", lineage="scl_a", score=71.6, low=66, high=75)
    older = run_card("card_1", lineage="scl_a", score=40, low=35, high=45)
    await store.score_runs.insert(SCOPE, score_run("run_old", cards=[older], created_at=at(2)))
    await store.score_runs.insert(
        SCOPE,
        score_run(
            "run_new",
            scorecard_ids=["card_1", "card_9"],
            cards=[scored, run_card("card_9", lineage="scl_b")],
            created_at=at(3),
        ),
    )
    await store.score_runs.insert(
        SCOPE, score_run("run_busy", scorecard_ids=["card_9"], cards=[run_card("card_9", lineage="scl_b")], created_at=at(5))
    )
    async with api_client(store, monkeypatch) as client:
        listed = {c["lineage"]: c["last_score"] for c in (await client.get(CARDS)).json()}
        detail = (await client.get(f"{CARDS}/card_2")).json()
    assert listed == {
        "scl_a": {
            "agreement": {"samples": 3, "sd": 2.0, "level": 5},
            "source_label": "https://acme.example",
            "version": 1,
            "run_id": "run_new",
            "score": 71.6,
            "low": 66.0,
            "high": 75.0,
            "scored_at": "2026-03-03T12:00:00Z",
        },
        "scl_b": None,
    }
    assert detail["last_score"] == listed["scl_a"]


async def test_another_organization_s_runs_never_score_a_card(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """Runs of another organization's project, even naming this card's revision id, are not this card's score."""
    stranger = ProjectScope(org_id="org_stranger", project_id="proj_x")
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    await store.score_runs.insert(
        stranger,
        score_run(
            "run_far",
            org_id="org_stranger",
            project_id="proj_x",
            cards=[run_card("card_1", score=99, low=99, high=99)],
        ),
    )
    async with api_client(store, monkeypatch) as client:
        assert [c["last_score"] for c in (await client.get(CARDS)).json()] == [None]


async def test_a_new_card_queues_its_avatar_and_every_revision_shows_it_once_drawn(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """The avatar is the card's, not a revision's: an edit and an archive-and-restore both keep the same picture."""
    async with api_client(store, monkeypatch) as client:
        card = await _create(client)
        assert card["avatar"] is None, "a card just saved has no picture yet"
        assert card["avatar_job"]["state"] == "queued", "saving the card queued its avatar"
        (listed,) = (await client.get(CARDS)).json()
        assert (listed["avatar"], listed["avatar_job"]["id"]) == (None, card["avatar_job"]["id"])
        # The job's result, as the worker would store it.
        await store.scorecard_avatars.keep(SCOPE, scorecard_avatar(lineage=card["lineage"]))
        (listed,) = (await client.get(CARDS)).json()
        assert listed["avatar"] == TINY_WEBP
        assert listed["avatar_job"] is None, "a card with its avatar reports no job: there is nothing to wait for"
        edit = {"name": "Pricing for buyers"}
        newer = (await client.post(f"{CARDS}/{card['id']}/versions", json=edit)).json()
        assert (newer["version"], newer["avatar"]) == (2, TINY_WEBP), "a renamed card keeps its face"
        assert (await client.get(f"{CARDS}/{card['id']}")).json()["avatar"] == TINY_WEBP, "so does its old revision"
        archived = (await client.post(f"{CARDS}/{newer['id']}/archive", json={"archived": True})).json()
        restored = (await client.post(f"{CARDS}/{archived['id']}/archive", json={"archived": False})).json()
        assert restored["avatar"] == TINY_WEBP
    assert await store.jobs.count(SCOPE) == 1, "no edit asked for a second picture"


async def test_a_card_without_an_avatar_can_ask_for_one_and_only_one(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """A card from before avatars asks once; a repeat while it is drawn, or once it has one, is refused with 409."""
    card = await store.scorecards.insert(SCOPE, scorecard())
    path = f"{CARDS}/{card.id}/avatar"
    async with api_client(store, monkeypatch) as client:
        (listed,) = (await client.get(CARDS)).json()
        assert (listed["avatar"], listed["avatar_job"]) == (None, None), "nothing was ever asked for this card"
        asked = await client.post(path)
        assert asked.status_code == 201, asked.text
        assert asked.json()["state"] == "queued"
        again = await client.post(path)
        assert (again.status_code, again.json()["detail"]) == (409, "This is already running. Wait for it to finish.")
        (listed,) = (await client.get(CARDS)).json()
        assert listed["avatar_job"]["id"] == asked.json()["id"]
        assert (await client.post(f"{CARDS}/card_missing/avatar")).status_code == 404
        await store.scorecard_avatars.keep(SCOPE, scorecard_avatar(lineage=card.lineage))
        done = await client.post(path)
        assert (done.status_code, done.json()["detail"]) == (409, "This scorecard already has an avatar.")
    assert await store.jobs.count(SCOPE) == 1


async def test_a_failed_avatar_job_is_listed_so_the_next_visit_can_ask_again(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """After a failure the card still has no picture, says so through its job, and accepts a new request."""
    card = await store.scorecards.insert(SCOPE, scorecard())
    path = f"{CARDS}/{card.id}/avatar"
    async with api_client(store, monkeypatch) as client:
        first = (await client.post(path)).json()
        await store.jobs.update(SCOPE, first["id"], JobPatch(state=JobState.failed, error="The model could not be reached."))
        (listed,) = (await client.get(CARDS)).json()
        assert (listed["avatar"], listed["avatar_job"]["state"]) == (None, "failed")
        retried = await client.post(path)
        assert retried.status_code == 201 and retried.json()["id"] != first["id"]


async def test_a_draft_job_cannot_be_used_to_publish_in_another_project(store, project, monkeypatch, queue):
    """A draft reference never grants access to another project's generated rubric."""
    sibling = Project(id="proj_sibling", org_id=project.org_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.org, sibling)
    asking = {"request_id": "draft-a", "name": "Pricing", "description": "Is it plain?", "source": {"kind": "none"}}
    async with api_client(store, monkeypatch) as client:
        response = await client.post(f"{CARDS}/drafts", json=asking | {"base_id": "card_missing"})
        assert response.status_code == 404
        job = (await client.post(f"{CARDS}/drafts", json=asking)).json()
        body = asking | {"origin": "described", "draft_job_id": job["id"]}
        assert (await client.post("/api/projects/proj_sibling/scorecards", json=body)).status_code == 404
        assert (await client.post(CARDS, json=body)).status_code == 404


async def test_a_shared_proposal_keeps_its_version_after_withdrawal_without_an_import(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """A completed draft can become a standalone card after a new draft would be refused."""
    await seed_directory(store)
    listing = (await store.directory.listings())[0]
    assert listing.published is not None
    source = {"kind": "personas", "persona_refs": [{"kind": "shared", "listing_id": listing.id}]}
    request = DraftRequest.model_validate(
        {
            "request_id": "req-shared",
            "name": "Buyer clarity",
            "description": "Does the page explain the terms?",
            "source": source,
        }
    )
    async with api_client(store, monkeypatch) as client:
        posted = await client.post(f"{CARDS}/drafts", json=request.model_dump(mode="json"))
        assert posted.status_code == 201, posted.text
        job_id = posted.json()["id"]

        async def assess(llm, model, criteria, context, number, *, cache):
            return CalibrationAttempt(round=number, score=80)

        monkeypatch.setattr(drafts, "assess", assess)
        llm, prompts = replying(
            ProposedCard(
                criteria=[
                    ProposedCriterion(
                        question="Clarity of terms",
                        weight=1,
                        anchors=[ProposedAnchor(score=score, text=f"At {score}.") for score in CALIBRATED_SCORES],
                    ),
                ]
            ),
            store=store,
        )
        await execute_draft(store, llm, Settings(), SCOPE, job_id, request=request)
        assert any(
            isinstance(part, UserPromptPart)
            and isinstance(part.content, str)
            and listing.published.claims[0].statement in part.content
            for message in prompts[0]
            for part in message.parts
        )
        assert await store.directory.decide(listing.id, listing.published.version, "withdraw", "")
        unavailable = await client.post(f"{CARDS}/drafts", json=request.model_dump(mode="json"))
        assert unavailable.status_code == 422, unavailable.text

        published = await client.post(
            CARDS,
            json={
                "request_id": request.request_id,
                "name": request.name,
                "description": request.description,
                "origin": "described",
                "source": source,
                "draft_job_id": job_id,
            },
        )
        assert published.status_code == 201, published.text
        card = published.json()
        assert card["shared_versions"] == [
            {
                "listing_id": listing.id,
                "name": listing.published.name,
                "version": listing.published.version,
            }
        ]
        assert (await client.get(f"{CARDS}/{card['id']}")).status_code == 200
        assert await store.personas.count(SCOPE) == 0 and await store.research.count(SCOPE) == 0
