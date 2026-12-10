"""The committees API over HTTP: saving, editing and removing a committee, the flag, the cap, and tenancy."""

from __future__ import annotations

from typing import Any

import pytest

from personascore.conftest import PROJECT_ID
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, committee, persona
from personascore.personas.backend.committees import MAX_COMMITTEES
from personascore.personas.backend.editorial import seed_directory

pytestmark = [pytest.mark.record_store, pytest.mark.component]

URL = f"/api/projects/{PROJECT_ID}/committees"


def _body(**fields: Any) -> dict[str, Any]:
    """A two-member committee weighting the product head above the finance lead."""
    members = [{"persona_id": "per_1", "authoring_weight": 3}, {"persona_id": "per_2", "authoring_weight": 1}]
    return {"name": " Procurement ", "description": "Who signs off a purchase.", "members": members} | fields


async def _two_personas(store: Store) -> None:
    await store.personas.insert(SCOPE, persona("per_1", name="Head of Product"))
    await store.personas.insert(SCOPE, persona("per_2", name="Finance lead"))


async def test_a_committee_can_be_saved_listed_edited_and_removed(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await _two_personas(store)
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(URL)).json() == []
        created = await client.post(URL, json=_body())
        assert created.status_code == 201, created.text
        body = created.json()
        assert (body["name"], body["description"]) == ("Procurement", "Who signs off a purchase.")
        assert [(m["persona_id"], m["name"], m["authoring_weight"]) for m in body["members"]] == [
            ("per_1", "Head of Product", 3),
            ("per_2", "Finance lead", 1),
        ]
        assert (await client.get(URL)).json() == [body]
        assert (await client.get(f"{URL}/{body['id']}")).json() == body

        edited = await client.patch(
            f"{URL}/{body['id']}", json={"members": [{"persona_id": "per_2", "authoring_weight": 4}]}
        )
        assert edited.status_code == 200, edited.text
        assert (edited.json()["name"], [m["authoring_weight"] for m in edited.json()["members"]]) == ("Procurement", [4])

        assert (await client.delete(f"{URL}/{body['id']}")).status_code == 204
        assert (await client.get(f"{URL}/{body['id']}")).status_code == 404
    events = await store.events.since(PROJECT_ID, 0, 10)
    assert [e["topics"] for e in events] == [["personas", "scorecards"]] * 3


async def test_a_committee_needs_a_name_and_at_least_one_persona_of_this_project_each_once(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await _two_personas(store)
    async with api_client(store, monkeypatch) as client:
        for broken in (
            {"name": "  "},
            {"members": []},
            {"members": [{"persona_id": "per_1", "authoring_weight": 2}, {"persona_id": "per_1", "authoring_weight": 1}]},
            {"members": [{"persona_id": "per_1", "authoring_weight": 5}]},
            {"members": [{"persona_id": "per_elsewhere", "authoring_weight": 2}]},
            {"colour": "teal"},
        ):
            assert (await client.post(URL, json=_body(**broken))).status_code == 422, broken
        created = (await client.post(URL, json=_body())).json()
        stranger = {"members": [{"persona_id": "per_elsewhere", "authoring_weight": 2}]}
        assert (await client.patch(f"{URL}/{created['id']}", json=stranger)).status_code == 422
        assert (await client.patch(f"{URL}/{created['id']}", json={"members": []})).status_code == 422
    assert len(await store.committees.list(SCOPE)) == 1


async def test_a_project_holds_a_limited_number_of_committees(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await _two_personas(store)
    for n in range(MAX_COMMITTEES):
        await store.committees.insert(SCOPE, committee(f"com_{n}"))
    async with api_client(store, monkeypatch) as client:
        refused = await client.post(URL, json=_body())
    assert refused.status_code == 409 and "committees" in refused.text


async def test_another_organization_cannot_see_save_edit_or_remove_the_project_s_committees(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await _two_personas(store)
    await store.committees.insert(SCOPE, committee())
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        listed = await client.get(URL)
        responses = [
            listed,
            await client.post(URL, json=_body()),
            await client.get(f"{URL}/com_1"),
            await client.patch(f"{URL}/com_1", json={"name": "Planted"}),
            await client.delete(f"{URL}/com_1"),
        ]
        missing = await client.get("/api/projects/proj_missing/committees")
    assert [r.status_code for r in responses] == [404] * 5
    assert listed.json() == missing.json(), "indistinguishable from a project that does not exist"
    found = await store.committees.get(SCOPE, "com_1")
    assert found is not None and found.name == "Procurement"


async def test_a_committee_of_another_project_cannot_be_reached_through_this_one(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    sibling = Project(id="proj_sibling", workspace_id=project.workspace_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.workspace, sibling)
    await store.committees.insert(sibling.scope, committee(project_id="proj_sibling"))
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(f"{URL}/com_1")).status_code == 404
        assert (await client.patch(f"{URL}/com_1", json={"name": "Moved"})).status_code == 404
        assert (await client.delete(f"{URL}/com_1")).status_code == 404
    assert await store.committees.count(sibling.scope) == 1


async def test_removing_a_persona_takes_it_off_its_committees(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await _two_personas(store)
    async with api_client(store, monkeypatch) as client:
        created = (await client.post(URL, json=_body())).json()
        assert (await client.delete(f"/api/projects/{PROJECT_ID}/personas/per_1")).status_code == 204
        after = (await client.get(f"{URL}/{created['id']}")).json()
    assert [m["persona_id"] for m in after["members"]] == ["per_2"]


async def test_an_edit_cannot_seat_a_persona_twice(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    await _two_personas(store)
    await store.committees.insert(SCOPE, committee())
    twice = {"members": [{"persona_id": "per_1", "authoring_weight": 2}, {"persona_id": "per_1", "authoring_weight": 1}]}
    async with api_client(store, monkeypatch) as client:
        assert (await client.patch(f"{URL}/com_1", json=twice)).status_code == 422
        assert (await client.patch(f"{URL}/com_missing", json={"name": "Nobody"})).status_code == 404
    found = await store.committees.get(SCOPE, "com_1")
    assert found is not None and len(found.members) == 2


async def test_shared_members_use_the_approved_listing_without_creating_a_project_persona(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """A shared member preserves its reference and weight, even after withdrawal."""
    await _two_personas(store)
    await seed_directory(store)
    listing = (await store.directory.listings())[0]
    assert listing.published is not None
    shared = {"kind": "shared", "listing_id": listing.id}
    async with api_client(store, monkeypatch) as client:
        result = await client.post(
            URL,
            json=_body(
                members=[
                    {"persona_id": "per_1", "authoring_weight": 3},
                    {"persona_ref": shared, "authoring_weight": 4},
                ]
            ),
        )
        assert result.status_code == 201, result.text
        result = result.json()
        member = result["members"][1]
        assert (member["persona_ref"], member["name"], member["authoring_weight"]) == (shared, listing.published.name, 4)
        assert await store.personas.count(SCOPE) == 2
        assert await store.research.count(SCOPE) == 0

        assert await store.directory.decide(listing.id, listing.published.snapshot_version, "withdraw", "")
        saved = (await client.get(f"{URL}/{result['id']}")).json()
        assert saved["members"][1]["persona_ref"] == shared
        assert saved["members"][1]["available"] is False
