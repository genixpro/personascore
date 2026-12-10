"""The personas API over HTTP: a project's personas, the cap, research, suggested personas, and tenancy."""

from __future__ import annotations

from uuid import uuid4

import httpx
import pytest

from personascore.conftest import PROJECT_ID, USER_ID, WORKSPACE_ID
from personascore.general.backend import work
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.billing.billing_testing import research_quote_id
from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, job, persona, research
from personascore.general.backend.store.suggestions import PersonaSuggestion, PersonaSuggestionSet
from personascore.general.backend.store.workspaces import Workspace
from personascore.ontology.backend.enums import BuyingRole, JobKind, JobState
from personascore.personas.backend.research import TASK
from personascore.personas.backend.suggestions import NO_BRIEF
from personascore.personas.backend.suggestions import TASK as SUGGEST_TASK

pytestmark = [pytest.mark.record_store, pytest.mark.component]

URL = f"/api/projects/{PROJECT_ID}/personas"
WIZARD = f"{URL}/wizard"
SECTIONS = ["role", "tools", "pains"]


async def _create(client: httpx.AsyncClient, **fields: object) -> httpx.Response:
    """Create a persona the one way the app offers, the wizard, with its research priced first as the app does.

    The first research of a workspace is free; a test that creates more funds the wallet first.
    """
    request_id = str(uuid4())
    quote = await research_quote_id(client, PROJECT_ID, authoring_request_id=request_id)
    return await client.post(
        WIZARD, json={"request_id": request_id, "research_modules": SECTIONS, "quote_id": quote} | fields
    )


async def test_a_persona_can_be_added_listed_and_removed(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(URL)).json() == []
        created = await _create(
            client,
            name=" Head of Product ",
            segment="B2B software, 20 to 80 people",
            description="Owns the roadmap; has no analysts.",
            buying_role="evaluator",
            default_committee_weight=3,
        )
        assert created.status_code == 201
        body = created.json()
        assert body["character"] is None and body["character_job"]["state"] == "queued"
        assert body["id"].startswith("per_")
        assert (body["name"], body["buying_role"], body["default_committee_weight"]) == ("Head of Product", "evaluator", 3)
        assert body["project_id"] == PROJECT_ID
        assert (await client.get(URL)).json() == [body]

        assert (await client.delete(f"{URL}/{body['id']}")).status_code == 204
        assert (await client.get(URL)).json() == []
        # Removing it again finds nothing.
        assert (await client.delete(f"{URL}/{body['id']}")).status_code == 404


async def test_favorites_are_saved_and_scoped_to_the_project(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    sibling = Project(id="proj_sibling", workspace_id=project.workspace_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.workspace, sibling)
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.personas.insert(sibling.scope, persona("per_2", project_id=sibling.id))
    favorite = f"{URL}/per_1/favorite"
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(URL)).json()[0]["favorited"] is False
        assert (await client.patch(f"{URL}/per_2/favorite", json={"favorited": True})).status_code == 404
        for _ in range(2):
            assert (await client.patch(favorite, json={"favorited": True})).status_code == 204
        assert (await client.get(URL)).json()[0]["favorited"] is True
        assert (await client.patch(favorite, json={"favorited": False})).status_code == 204
        assert (await client.get(URL)).json()[0]["favorited"] is False
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.patch(favorite, json={"favorited": True})).status_code == 404


async def test_existing_persona_can_request_its_first_portrait_once(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """The first request queues generation and a repeated click while it is running returns a conflict."""
    member = await store.personas.insert(SCOPE, persona())
    async with api_client(store, monkeypatch) as client:
        url = f"{URL}/{member.id}/character"
        assert (await client.post(url)).status_code == 201
        assert (await client.post(url)).status_code == 409
        assert (await client.post(f"{URL}/per_missing/character")).status_code == 404
    assert await store.jobs.count(SCOPE) == 1


async def test_only_a_name_is_required(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    async with api_client(store, monkeypatch) as client:
        body = (await _create(client, name="Security reviewer")).json()
    assert (body["segment"], body["description"], body["buying_role"], body["default_committee_weight"]) == (
        "",
        "",
        "user",
        2,
    )


async def test_the_form_s_mistakes_are_refused_with_422(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    async with api_client(store, monkeypatch) as client:
        for bad in (
            {"name": "  "},
            {"name": "A", "default_committee_weight": 5},
            {"name": "A", "buying_role": "king"},
            {"name": "A", "x": 1},
        ):
            assert (await _create(client, **bad)).status_code == 422
    assert await store.personas.count(SCOPE) == 0


async def test_adding_and_removing_tell_the_project_s_event_stream(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        created = (await _create(client, name="One")).json()
        after_add = await store.events.latest_seq(PROJECT_ID)
        await client.delete(f"{URL}/{created['id']}")
    events = await store.events.since(PROJECT_ID, 0, 10)
    # Added, its character queued, its research queued, then removed.
    assert [e["topics"] for e in events] == [["personas"], ["jobs", "personas"], ["jobs", "personas"], ["personas"]]
    assert await store.events.latest_seq(PROJECT_ID) == after_add + 1


async def test_another_user_cannot_see_add_or_remove_the_project_s_personas(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        character = await client.post(f"{URL}/per_1/character")
        assert character.status_code == 404
        listed = await client.get(URL)
        added = await client.post(WIZARD, json={"request_id": str(uuid4()), "research_modules": SECTIONS, "name": "Planted"})
        removed = await client.delete(f"{URL}/per_1")
        missing = await client.get("/api/projects/proj_missing/personas")
    assert (listed.status_code, added.status_code, removed.status_code) == (404, 404, 404)
    # Indistinguishable from a project that does not exist.
    assert listed.json() == missing.json()
    assert [p.id for p in await store.personas.list(SCOPE)] == ["per_1"]


async def test_a_persona_of_another_project_cannot_be_removed_through_this_one(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    # The caller is a member of both projects' workspace; the id simply is not in the project the path names.
    sibling = Project(id="proj_sibling", workspace_id=project.workspace_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.workspace, sibling)
    await store.personas.insert(sibling.scope, persona("per_1", project_id="proj_sibling"))
    async with api_client(store, monkeypatch) as client:
        assert (await client.delete(f"{URL}/per_1")).status_code == 404
    assert await store.personas.count(sibling.scope) == 1


# ---------------------------------------------------------------------------- research


async def test_a_persona_starts_with_no_research(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    await store.personas.insert(SCOPE, persona("per_1"))
    async with api_client(store, monkeypatch) as client:
        (listed,) = (await client.get(URL)).json()
        detail = (await client.get(f"{URL}/per_1")).json()
        missing = await client.get(f"{URL}/per_none")
    assert (listed["researched_at"], listed["research_job"]) == (None, None)
    assert detail == {**listed, "research": None}
    assert (missing.status_code, missing.json()["detail"]) == (404, "That persona was not found.")


async def test_research_is_started_as_a_job_shown_on_the_persona(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    async with api_client(store, monkeypatch) as client:
        started = await client.post(f"{URL}/per_1/research")
        assert started.status_code == 201
        running = started.json()
        assert (running["state"], running["done"], running["total"]) == ("queued", 0, 2)
        (queued,) = queue.named(TASK)
        assert queued.payload == {"workspace_id": WORKSPACE_ID, "project_id": PROJECT_ID, "job_id": running["id"]}
        # The list and the persona's own page both show the run, so either can draw its progress.
        (listed,) = (await client.get(URL)).json()
        assert listed["research_job"] == running
        assert (await client.get(f"{URL}/per_1")).json()["research_job"] == running

        again = await client.post(f"{URL}/per_1/research")
        assert (again.status_code, again.json()["detail"]) == (409, "This persona is already being researched.")
        assert (await client.post(f"{URL}/per_none/research")).status_code == 404
    assert len(queue.named(TASK)) == 1


async def test_the_daily_cap_on_research_is_a_409_that_says_why(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.jobs.insert(SCOPE, job("job_earlier", kind=JobKind.research, target_id="per_9", state=JobState.done))
    async with api_client(store, monkeypatch, settings=Settings(max_research_runs_per_day=1)) as client:
        refused = await client.post(f"{URL}/per_1/research")
    assert refused.status_code == 409
    assert "started 1 research runs in the last 24 hours" in refused.json()["detail"]


async def test_research_settings_are_saved_with_the_queued_run(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """An accepted selection is saved for the worker and a repeated confirmation queues no second run."""
    await store.personas.insert(SCOPE, persona("per_1"))
    old = await store.research.insert(SCOPE, research("res_1"))
    async with api_client(store, monkeypatch) as client:
        quote = await research_quote_id(client, PROJECT_ID, persona_id="per_1")
        path = f"{URL}/per_1/research"
        selected = {"research_modules": ["tools", "role"]}
        started = await client.post(path, params={"quote_id": quote}, json=selected)
        assert started.status_code == 201, started.text
        saved = (await client.get(f"{URL}/per_1")).json()
        assert saved["research_modules"] == ["role", "tools"]
        assert saved["research"]["id"] == old.id
        assert saved["research_job"] == started.json()
        again = await client.post(path, params={"quote_id": quote}, json=selected)
        assert again.json() == started.json()
        next_quote = await research_quote_id(client, PROJECT_ID, persona_id="per_1")
        refused = await client.post(path, params={"quote_id": next_quote}, json={"research_modules": ["role", "buying"]})
        assert refused.status_code == 409, refused.text
        assert (await client.get(f"{URL}/per_1")).json()["research_modules"] == ["role", "tools"]
    assert [task.payload["job_id"] for task in queue.named(TASK)] == [started.json()["id"]]


async def test_invalid_or_unconfirmed_settings_leave_research_untouched(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """An invalid selection or a missing quote cannot change settings or start a run."""
    await store.personas.insert(SCOPE, persona("per_1"))
    async with api_client(store, monkeypatch) as client:
        path = f"{URL}/per_1/research"
        assert (await client.post(path, json={"research_modules": ["role"]})).status_code == 422
        assert (await client.post(path, json={"research_modules": ["role", "tools"]})).status_code == 409
        assert (await client.get(f"{URL}/per_1")).json()["research_modules"] == ["role", "pains", "triggers", "objections"]
    assert queue.named(TASK) == []


async def test_saving_unchanged_research_settings_starts_nothing(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """A quote for the saved selection starts no run and remains available for a genuine change."""
    await store.personas.insert(SCOPE, persona("per_1"))
    async with api_client(store, monkeypatch) as client:
        quote = await research_quote_id(client, PROJECT_ID, persona_id="per_1")
        path = f"{URL}/per_1/research"
        unchanged = {"research_modules": ["objections", "pains", "role", "triggers"]}
        refused = await client.post(path, params={"quote_id": quote}, json=unchanged)
        assert refused.status_code == 409, refused.text
        assert queue.named(TASK) == []
        changed = await client.post(path, params={"quote_id": quote}, json={"research_modules": ["role", "tools"]})
        assert changed.status_code == 201, changed.text


async def test_a_persona_s_research_is_sent_with_each_claim_s_backing_and_its_sources(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    done = job("job_1", kind=JobKind.research, target_id="per_1", state=JobState.done, done=2, total=2, cost_usd=0.12)
    await store.jobs.insert(SCOPE, done)
    found = await store.research.insert(SCOPE, research("res_1"))
    async with api_client(store, monkeypatch) as client:
        detail = (await client.get(f"{URL}/per_1")).json()
        (listed,) = (await client.get(URL)).json()
    assert listed["researched_at"] == detail["researched_at"] is not None
    assert (detail["research_job"]["state"], detail["research_job"]["cost_usd"]) == ("done", 0.12)
    body = detail["research"]
    assert (body["id"], body["model"], body["role_summary"]) == ("res_1", found.model, found.role_summary)
    assert body["claims"] == [
        {
            "id": "claim_1",
            "kind": "pain",
            "statement": "Event tracking breaks without warning when the front end changes.",
            "source_ids": ["src_1"],
            "backing": "first_hand",
        },
        # No source: sent, marked as having no backing, for the screen to show apart from the findings.
        {"id": "claim_2", "kind": "objection", "statement": "Setup will eat a sprint.", "source_ids": [], "backing": "none"},
    ]
    assert body["sources"] == [
        {
            "id": "src_1",
            "url": "https://www.reddit.com/r/ProductManagement/comments/src_1/",
            "domain": "reddit.com",
            "title": "",
            "kind": "practitioner_account",
        }
    ]


async def test_another_user_cannot_read_or_start_a_persona_s_research(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.personas.insert(SCOPE, persona("per_1"))
    await store.research.insert(SCOPE, research("res_1"))
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        read = await client.get(f"{URL}/per_1")
        started = await client.post(f"{URL}/per_1/research", json={"research_modules": ["role", "tools"]})
        missing = await client.get("/api/projects/proj_missing/personas/per_1")
    assert (read.status_code, started.status_code) == (404, 404)
    # Indistinguishable from a project that does not exist.
    assert read.json() == missing.json()
    assert queue.named(TASK) == [] and await store.jobs.count(SCOPE) == 0


async def test_a_persona_of_another_project_cannot_be_read_or_researched_through_this_one(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    sibling = Project(id="proj_sibling", workspace_id=project.workspace_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.workspace, sibling)
    await store.personas.insert(sibling.scope, persona("per_1", project_id="proj_sibling"))
    await store.research.insert(sibling.scope, research("res_1", project_id="proj_sibling"))
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(f"{URL}/per_1")).status_code == 404
        assert (await client.post(f"{URL}/per_1/research")).status_code == 404
        assert (await client.get(URL)).json() == []
    assert queue.named(TASK) == []


# ---------------------------------------------------------------------------- suggested personas


def _suggestions(project_id: str = PROJECT_ID, **fields: object) -> PersonaSuggestionSet:
    suggestions = [
        PersonaSuggestion(
            id="suggestion_1", name="Head of Product", buying_role=BuyingRole.evaluator, weight=3, reason="Chooses."
        ),
        PersonaSuggestion(id="suggestion_2", name="Founder and CEO", buying_role=BuyingRole.budget_owner, weight=4),
    ]
    base = {
        "id": "sug_1",
        "workspace_id": WORKSPACE_ID,
        "project_id": project_id,
        "job_id": "job_1",
        "model": "m",
        "created_by": USER_ID,
    }
    return PersonaSuggestionSet.model_validate(base | {"suggestions": suggestions} | fields)


async def test_suggesting_personas_starts_a_job_and_shows_the_newest_candidates(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(f"{URL}/suggestions")).json() == {
            "id": None,
            "job": None,
            "created_at": None,
            "suggestions": [],
        }
        started = await client.post(f"{URL}/suggestions")
        assert started.status_code == 201 and started.json()["state"] == "queued"
        assert len(queue.named(SUGGEST_TASK)) == 1
        assert (await client.get(f"{URL}/suggestions")).json()["job"] == started.json()
        again = await client.post(f"{URL}/suggestions")
        assert (again.status_code, again.json()) == (409, {"detail": "This is already running. Wait for it to finish."})

        await store.persona_suggestion_sets.insert(SCOPE, _suggestions())
        shown = (await client.get(f"{URL}/suggestions")).json()
        assert shown["created_at"] and [c["name"] for c in shown["suggestions"]] == ["Head of Product", "Founder and CEO"]
        assert shown["suggestions"][0] == {
            "id": "suggestion_1",
            "name": "Head of Product",
            "segment": "",
            "description": "",
            "buying_role": "evaluator",
            "weight": 3,
            "reason": "Chooses.",
        }
        # Adding a suggested persona is the ordinary wizard, and it is then no longer a suggestion.
        added = await _create(client, name="head of product", buying_role="evaluator", default_committee_weight=3)
        assert added.status_code == 201
        assert [c["name"] for c in (await client.get(f"{URL}/suggestions")).json()["suggestions"]] == ["Founder and CEO"]


async def test_personas_cannot_be_suggested_for_a_product_with_no_description(
    store: Store, workspace: Workspace, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    bare = Project(id="proj_bare", workspace_id=WORKSPACE_ID, name="Bare", created_by=USER_ID)
    await store.projects.insert(bare.scope.workspace, bare)
    async with api_client(store, monkeypatch) as client:
        refused = await client.post("/api/projects/proj_bare/personas/suggestions")
    assert (refused.status_code, refused.json()) == (409, {"detail": NO_BRIEF})
    assert queue.named(SUGGEST_TASK) == []


async def test_another_user_cannot_read_or_start_a_project_s_suggestions_and_a_sibling_project_s_stay_its_own(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    await store.persona_suggestion_sets.insert(SCOPE, _suggestions())
    sibling = Project(id="proj_sibling", workspace_id=project.workspace_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.workspace, sibling)
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        read = await client.get(f"{URL}/suggestions")
        started = await client.post(f"{URL}/suggestions")
    assert (read.status_code, started.status_code) == (404, 404)
    assert queue.named(SUGGEST_TASK) == []
    async with api_client(store, monkeypatch) as client:
        assert (await client.get("/api/projects/proj_sibling/personas/suggestions")).json()["suggestions"] == []


# ---------------------------------------------------------------------------- the creation wizard

DRAFT = {
    "request_id": "6f1c2b8e-0d5e-4b7a-9f3e-2a1d4c5b6e7f",
    "name": "Head of Product",
    "segment": "B2B software, 20 to 80 people",
    "buying_role": "evaluator",
    "default_committee_weight": 3,
    "research_modules": ["role", "tools", "pains"],
}


async def test_the_wizard_creates_the_persona_with_its_sections_and_starts_its_research_and_character(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, queue: work.MemoryQueue
):
    async with api_client(store, monkeypatch) as client:
        quote = await research_quote_id(client, PROJECT_ID, authoring_request_id=DRAFT["request_id"])
        created = await client.post(WIZARD, json=DRAFT | {"quote_id": quote})
    assert created.status_code == 201
    body = created.json()
    assert body["research_modules"] == ["role", "pains", "tools"], "kept once each, in the fixed order"
    assert body["research_job"]["state"] == "queued" and body["character_job"]["state"] == "queued"
    stored = await store.personas.get(SCOPE, body["id"])
    assert stored is not None and (stored.name, stored.default_committee_weight) == ("Head of Product", 3)
    assert len(queue.named(TASK)) == 1


async def test_a_repeated_wizard_submission_returns_the_persona_it_already_made(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, queue: work.MemoryQueue
):
    async with api_client(store, monkeypatch) as client:
        priced = DRAFT | {"quote_id": await research_quote_id(client, PROJECT_ID, authoring_request_id=DRAFT["request_id"])}
        first = (await client.post(WIZARD, json=priced)).json()
        again = await client.post(WIZARD, json=priced)
    assert again.status_code == 201 and again.json()["id"] == first["id"]
    assert again.json()["research_job"]["id"] == first["research_job"]["id"]
    assert await store.personas.count(SCOPE) == 1 and len(queue.named(TASK)) == 1


async def test_a_wizard_submission_that_would_be_refused_writes_nothing(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """The persona cap, the day's research runs and an unusable price each refuse before the persona exists."""
    await store.jobs.insert(SCOPE, job("job_earlier", kind=JobKind.research, target_id="per_9", state=JobState.done))
    capped = Settings(max_research_runs_per_day=1)
    async with api_client(store, monkeypatch, settings=capped) as client:
        refused = await client.post(WIZARD, json=DRAFT)
    assert refused.status_code == 409 and "research runs" in refused.json()["detail"]
    async with api_client(store, monkeypatch) as client:
        unpriced = await client.post(WIZARD, json=DRAFT)
        stale = await client.post(WIZARD, json=DRAFT | {"quote_id": "job_nope"})
    assert unpriced.status_code == 409 and "Price" in unpriced.json()["detail"]
    assert stale.status_code == 409 and "Refresh" in stale.json()["detail"]
    for n in range(12):
        await store.personas.insert(SCOPE, persona(f"per_{n}"))
    async with api_client(store, monkeypatch) as client:
        full = await client.post(WIZARD, json=DRAFT)
    assert full.status_code == 409 and "12 personas" in full.json()["detail"]
    assert await store.personas.count(SCOPE) == 12


async def test_research_priced_for_the_draft_is_reserved_for_the_persona_the_wizard_creates(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, queue: work.MemoryQueue
):
    async with api_client(store, monkeypatch) as client:
        quote = await research_quote_id(client, PROJECT_ID, authoring_request_id=DRAFT["request_id"])
        created = await client.post(WIZARD, json=DRAFT | {"quote_id": quote})
    assert created.status_code == 201
    priced = await store.quotes.get(SCOPE, quote)
    assert priced is not None
    assert created.json()["research_job"]["id"] == priced.job_id
    assert priced.job_id != quote


async def test_a_wizard_persona_whose_research_loses_a_race_after_the_checks_is_kept_without_research(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, queue: work.MemoryQueue
):
    """Research refused after the persona is written leaves the persona, whose page offers the research again."""
    from personascore.personas.backend import routes
    from personascore.personas.backend.research import ResearchRefusedError

    async def refused(*_args: object, **_kwargs: object) -> None:
        raise ResearchRefusedError("This persona is already being researched.")

    monkeypatch.setattr(routes, "start_research", refused)
    async with api_client(store, monkeypatch) as client:
        quote = await research_quote_id(client, PROJECT_ID, authoring_request_id=DRAFT["request_id"])
        created = await client.post(WIZARD, json=DRAFT | {"quote_id": quote})
    assert created.status_code == 201 and created.json()["research_job"] is None
    assert await store.personas.count(SCOPE) == 1 and queue.named(TASK) == []


async def test_the_wizard_asks_for_the_role_and_at_least_one_more_section(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        assert (await client.post(WIZARD, json=DRAFT | {"research_modules": ["role"]})).status_code == 422
        assert (await client.post(WIZARD, json=DRAFT | {"research_modules": ["pains"]})).status_code == 422
    assert await store.personas.count(SCOPE) == 0


async def test_a_user_from_another_organization_cannot_create_through_the_wizard(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.post(WIZARD, json=DRAFT)).status_code == 404
    assert await store.personas.count(SCOPE) == 0
