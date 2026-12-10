"""The workspace API over HTTP: the signed-in user's workspaces, and listing, creating and opening projects.

Each test runs the real app in memory on the test database, signed in as one user; the tenancy tests here sign in
as a second user to show that one tenant cannot see or change another's projects.
"""

from __future__ import annotations

import asyncio

import pytest

from personascore.conftest import PROJECT_ID, USER_ID, WORKSPACE_ID
from personascore.general.backend import work
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.jobs import JobPatch
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE
from personascore.general.backend.store.suggestions import ProductAnalysis
from personascore.general.backend.store.workspaces import Workspace
from personascore.ontology.backend.enums import JobKind, JobState
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.workspace.backend.analysis import NO_ADDRESS, TASK

pytestmark = [pytest.mark.record_store, pytest.mark.component]


async def test_me_creates_a_personal_organization_on_first_sign_in(store: Store, monkeypatch: pytest.MonkeyPatch):
    await store.ensure_indexes()
    async with api_client(store, monkeypatch) as client:
        first = (await client.get("/api/me")).json()
        again = (await client.get("/api/me")).json()
    assert first["user_id"] == USER_ID
    assert first["email"] == "t@example.com"
    (workspace,) = first["workspaces"]
    assert workspace["name"] == "Tess Tester's workspace"
    assert workspace["role"] == "owner"
    assert workspace["personal"] is True
    assert workspace["id"].startswith("workspace_")
    # Signing in again finds the same workspace rather than making another.
    assert again == first


async def test_new_personal_workspace_receives_configured_starter_scores_once(
    store: Store, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("PERSONAL_STARTER_CREDITS", "100")
    settings = Settings(billing_mode="prepaid")
    await store.ensure_indexes()
    existing = await store.workspaces.ensure_personal(OTHER_USER.user_id, "Existing personal workspace")

    async with api_client(store, monkeypatch, settings=settings) as client:
        first, repeated = await asyncio.gather(client.get("/api/me"), client.get("/api/me"))
        workspace_id = first.json()["workspaces"][0]["id"]
        assert repeated.json()["workspaces"][0]["id"] == workspace_id
        wallet = (await client.get(f"/api/workspaces/{workspace_id}/billing")).json()
        assert wallet["balance_credits"] == "100"
        assert wallet["free_research"] is True
        assert [(row["credit_change"], row["starter"]) for row in wallet["history"]] == [("100", True)]
        team_wallet = (await client.get(f"/api/workspaces/{workspace.id}/billing")).json()
        assert team_wallet["balance_credits"] == "8"

    async with api_client(store, monkeypatch, user=OTHER_USER, settings=settings) as client:
        assert (await client.get("/api/me")).json()["workspaces"][0]["id"] == existing.id
        assert (await client.get(f"/api/workspaces/{existing.id}/billing")).json()["balance_credits"] == "8"


async def test_me_lists_the_personal_organization_first(store: Store, workspace: Workspace, monkeypatch: pytest.MonkeyPatch):
    # The `workspace` fixture is a team workspace the user joined before their personal one existed.
    async with api_client(store, monkeypatch) as client:
        workspaces = (await client.get("/api/me")).json()["workspaces"]
    assert [(o["personal"], o["name"]) for o in workspaces] == [(True, "Tess Tester's workspace"), (False, "Test workspace")]


async def test_every_owner_and_only_an_owner_may_manage_a_workspace_s_api_keys(
    store: Store, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
):
    """The public API is open to every workspace: an owner sees API keys, a member does not."""
    from personascore.ontology.backend.enums import MemberRole

    await store.memberships.add(WORKSPACE_ID, OTHER_USER.user_id, MemberRole.member)
    async with api_client(store, monkeypatch) as client:
        owned = {o["id"]: o["manage_api_keys"] for o in (await client.get("/api/me")).json()["workspaces"]}
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        joined = {o["id"]: o["manage_api_keys"] for o in (await client.get("/api/me")).json()["workspaces"]}
    assert set(owned.values()) == {True}, "the user owns their personal and the team workspace"
    assert joined[WORKSPACE_ID] is False


async def test_a_project_can_be_created_listed_and_opened(
    store: Store, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(f"/api/workspaces/{WORKSPACE_ID}/projects")).json() == []
        created = await client.post(
            f"/api/workspaces/{WORKSPACE_ID}/projects",
            json={
                "name": " Acme onboarding ",
                "product": {"url": "https://acme.example", "description": "For small teams."},
            },
        )
        assert created.status_code == 201
        project = created.json()
        assert project["name"] == "Acme onboarding"
        assert project["workspace_id"] == WORKSPACE_ID
        assert project["product"] == {
            "url": "https://acme.example",
            "description": "For small teams.",
            "category": "",
            "alternatives": [],
        }
        assert project["created_by"] == USER_ID
        assert project["created_at"]

        assert (await client.get(f"/api/workspaces/{WORKSPACE_ID}/projects")).json() == [project]
        assert (await client.get(f"/api/projects/{project['id']}")).json() == project


async def test_the_form_s_mistakes_are_refused_with_422(store: Store, workspace: Workspace, monkeypatch: pytest.MonkeyPatch):
    async with api_client(store, monkeypatch) as client:
        for body in ({"name": "  "}, {"name": "Acme", "product": {"url": "javascript:alert(1)"}}, {"name": "Acme", "x": 1}):
            assert (await client.post(f"/api/workspaces/{WORKSPACE_ID}/projects", json=body)).status_code == 422
    assert await store.projects.count(WorkspaceScope(WORKSPACE_ID)) == 0


async def test_creating_past_the_cap_is_a_409_that_says_why(
    store: Store, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch, settings=Settings(max_projects_per_workspace=1)) as client:
        assert (await client.post(f"/api/workspaces/{WORKSPACE_ID}/projects", json={"name": "One"})).status_code == 201
        refused = await client.post(f"/api/workspaces/{WORKSPACE_ID}/projects", json={"name": "Two"})
    assert refused.status_code == 409
    assert refused.json() == {"detail": "This workspace already has 1 projects, the most it can hold."}
    assert await store.projects.count(WorkspaceScope(WORKSPACE_ID)) == 1


async def test_another_user_cannot_see_or_open_the_organizations_projects(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        listed = await client.get(f"/api/workspaces/{WORKSPACE_ID}/projects")
        opened = await client.get(f"/api/projects/{PROJECT_ID}")
        missing = await client.get("/api/projects/proj_missing")
        # Their own account works, and shows nothing of the other tenant.
        me = (await client.get("/api/me")).json()
        own = await client.get(f"/api/workspaces/{me['workspaces'][0]['id']}/projects")
    assert listed.status_code == 404
    assert opened.status_code == 404
    # Indistinguishable from a project that does not exist.
    assert opened.json() == missing.json()
    assert [o["id"] for o in me["workspaces"]] != [WORKSPACE_ID]
    assert own.json() == []


async def test_another_user_cannot_create_a_project_in_the_organization(
    store: Store, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        refused = await client.post(f"/api/workspaces/{WORKSPACE_ID}/projects", json={"name": "Planted"})
    assert refused.status_code == 404
    assert await store.projects.count(WorkspaceScope(WORKSPACE_ID)) == 0


# ---------------------------------------------------------------------------- the product and reading its website

PRODUCT = f"/api/projects/{PROJECT_ID}/product"
DESCRIBED = {
    "url": "https://acme.example.com",
    "description": "Shows small product teams which features their accounts use.",
    "category": "product analytics",
    "alternatives": ["Mixpanel", "Amplitude"],
}


async def test_the_product_s_description_is_replaced_whole_and_the_project_s_screens_are_told(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        before = (await client.get(PRODUCT)).json()
        assert before == {
            "product": {
                "url": "https://acme.example",
                "description": "Onboarding software for small teams.",
                "category": "",
                "alternatives": [],
            },
            "analysis": None,
            "analysis_job": None,
        }
        saved = await client.put(
            PRODUCT, json={"product": DESCRIBED | {"alternatives": [" Mixpanel ", "mixpanel", "Amplitude"]}}
        )
        assert saved.status_code == 200 and saved.json()["product"] == DESCRIBED
        assert (await client.get(PRODUCT)).json()["product"] == DESCRIBED
        # Whole, not merged: a field left out is cleared.
        cleared = await client.put(PRODUCT, json={"product": {"description": "Only a brief."}})
        assert cleared.json()["product"] == {"url": None, "description": "Only a brief.", "category": "", "alternatives": []}
    assert [e["topics"] for e in await store.events.since(PROJECT_ID, 0, 10)] == [["project"], ["project"]]


async def test_a_product_description_s_mistakes_are_refused_with_422(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    bad = (
        {"url": "file:///etc/passwd"},
        {"category": "c" * 81},
        {"alternatives": ["a", "b", "c", "d", "e", "f"]},
        {"alternatives": [" "]},
        {"name": "Renamed"},
    )
    async with api_client(store, monkeypatch) as client:
        for body in bad:
            assert (await client.put(PRODUCT, json={"product": body})).status_code == 422, body
        assert (await client.post(f"{PRODUCT}/analysis", json={"url": "javascript:alert(1)"})).status_code == 422
        assert (await client.get(PRODUCT)).json()["product"]["description"] == "Onboarding software for small teams."


async def test_reading_the_website_starts_a_job_and_its_proposal_is_shown_beside_the_saved_description(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        started = await client.post(f"{PRODUCT}/analysis", json={"url": "https://acme.example.com"})
        assert started.status_code == 201
        job = started.json()
        assert (job["state"], job["total"]) == ("queued", 2)
        assert queue.named(TASK)[0].payload["url"] == "https://acme.example.com"
        assert (await client.get(PRODUCT)).json()["analysis_job"] == job
        # One at a time, with the reason in words.
        again = await client.post(f"{PRODUCT}/analysis", json={})
        assert (again.status_code, again.json()) == (409, {"detail": "This is already running. Wait for it to finish."})

        await store.jobs.update(SCOPE, job["id"], JobPatch(state=JobState.done))
        proposal = ProductAnalysis(
            id="pan_1",
            workspace_id=project.workspace_id,
            project_id=PROJECT_ID,
            job_id=job["id"],
            model="m",
            url="https://acme.example.com",
            description="Proposed brief.",
            category="product analytics",
            alternatives=["Mixpanel"],
            created_by=USER_ID,
        )
        await store.product_analyses.insert(SCOPE, proposal)
        shown = (await client.get(PRODUCT)).json()
    assert shown["analysis"] == {
        "id": "pan_1",
        "created_at": shown["analysis"]["created_at"],
        "url": "https://acme.example.com",
        "description": "Proposed brief.",
        "category": "product analytics",
        "alternatives": ["Mixpanel"],
    }
    # The proposal is not the description: that stays as saved until the user accepts it.
    assert shown["product"]["description"] == "Onboarding software for small teams."


async def test_a_private_address_is_not_read(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        refused = await client.post(f"{PRODUCT}/analysis", json={"url": "http://169.254.169.254/latest/meta-data"})
    assert (refused.status_code, refused.json()) == (409, {"detail": NO_ADDRESS})
    assert queue.named(TASK) == []


async def test_another_user_cannot_read_change_or_analyse_the_project_s_product(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        read = await client.get(PRODUCT)
        changed = await client.put(PRODUCT, json=DESCRIBED)
        started = await client.post(f"{PRODUCT}/analysis", json={})
        missing = await client.get("/api/projects/proj_missing/product")
    assert (read.status_code, changed.status_code, started.status_code) == (404, 404, 404)
    assert read.json() == missing.json()
    unchanged = await store.projects.get(WorkspaceScope(WORKSPACE_ID), PROJECT_ID)
    assert unchanged is not None and unchanged.product == project.product
    assert queue.named(TASK) == [] and await store.jobs.count_active(SCOPE, JobKind.product_analysis) == 0


async def test_member_can_resolve_the_same_project_address_from_old_and_readable_values(store, project, monkeypatch):
    """The browser can keep its cache identity while replacing a legacy member link."""
    from personascore.general.backend.store.store_testing import persona

    await store.personas.insert(SCOPE, persona())
    async with api_client(store, monkeypatch) as client:
        workspace = await client.get(f"/api/workspaces/{WORKSPACE_ID}/address")
        assert workspace.json() == {"id": WORKSPACE_ID, "segment": "test-workspace"}
        assert (await client.get("/api/workspaces/test-workspace/address")).json() == workspace.json()

        old = await client.get(f"/api/projects/{PROJECT_ID}/address", params={"persona": "per_1", "run": "run_missing"})
        new = await client.get("/api/projects/acme-onboarding/address", params={"persona": "head-of-product"})
        assert old.status_code == new.status_code == 200
        assert (
            old.json()
            == new.json()
            == {
                "project": {"id": PROJECT_ID, "segment": "acme-onboarding"},
                "resources": {"persona": {"id": "per_1", "segment": "head-of-product"}},
            }
        )
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.get("/api/workspaces/test-workspace/address")).status_code == 404
        assert (await client.get("/api/projects/acme-onboarding/address")).status_code == 404


async def test_creating_project_with_portable_brief_preserves_market_context(
    store: Store, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        created = await client.post(
            f"/api/workspaces/{WORKSPACE_ID}/projects",
            json={
                "name": "Hosted study",
                "product": {
                    "category": "Analytics",
                    "alternatives": ["Manual review"],
                    "url": "https://example.test",
                    "description": "A short brief",
                },
            },
        )
        assert created.status_code == 201
        assert created.json()["product"]["alternatives"] == ["Manual review"]
