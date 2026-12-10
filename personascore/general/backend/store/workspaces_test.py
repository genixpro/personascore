"""The organizations repository: storage shape, lookups, and the one-personal-organization-per-user guarantee."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from personascore.general.backend.store import Store
from personascore.general.backend.store.workspaces import Workspace, personal_name


@pytest.mark.unit
@pytest.mark.parametrize(
    ("email", "name", "expected"),
    [
        ("ada@example.com", "Ada Lovelace", "Ada Lovelace's workspace"),
        ("ada@example.com", "  ", "ada's workspace"),
        ("ada@example.com", None, "ada's workspace"),
        (None, None, "My workspace"),
        ("not-an-address", None, "My workspace"),
    ],
)
def test_a_personal_organization_is_named_after_its_user(email: str | None, name: str | None, expected: str):
    assert personal_name(email, name) == expected


@pytest.mark.unit
def test_an_organization_id_must_be_an_workspace_id():
    with pytest.raises(ValidationError):
        Workspace(id="proj_1", name="Acme", created_by="u1")
    with pytest.raises(ValidationError):
        Workspace(id="workspace_1", name="", created_by="u1")


@pytest.mark.record_store
@pytest.mark.component
async def test_an_organization_is_stored_under_its_id_and_read_back(store: Store):
    workspace = await store.workspaces.insert(Workspace(id="workspace_acme", name="Acme", created_by="u1"))
    # The id is the document's `_id`: a second `id` field would mean lookups by id silently miss.
    doc = await store.db["workspaces"].find_one({"_id": "workspace_acme"})
    assert doc is not None
    assert "id" not in doc
    assert await store.workspaces.get("workspace_acme") == workspace
    assert await store.workspaces.get("workspace_missing") is None


@pytest.mark.record_store
@pytest.mark.component
async def test_get_many_returns_the_matches_oldest_first(store: Store):
    first = await store.workspaces.insert(Workspace(id="workspace_a", name="A", created_by="u1"))
    await asyncio.sleep(0.002)  # created_at has millisecond precision in MongoDB
    second = await store.workspaces.insert(Workspace(id="workspace_b", name="B", created_by="u1"))
    assert await store.workspaces.get_many(["workspace_b", "workspace_missing", "workspace_a"]) == [first, second]
    assert await store.workspaces.get_many([]) == []


@pytest.mark.record_store
@pytest.mark.component
async def test_the_personal_organization_is_created_once_and_never_renamed(store: Store):
    await store.workspaces.ensure_indexes()
    first = await store.workspaces.ensure_personal("u1", "Ada's workspace")
    assert first.personal_for == "u1"
    assert first.created_by == "u1"
    assert first.id.startswith("workspace_")
    again = await store.workspaces.ensure_personal("u1", "A different name")
    assert again == first
    other = await store.workspaces.ensure_personal("u2", "Bob's workspace")
    assert other.id != first.id
    assert await store.db["workspaces"].count_documents({}) == 2


@pytest.mark.record_store
@pytest.mark.component
async def test_first_requests_racing_each_other_get_the_same_personal_organization(store: Store):
    await store.workspaces.ensure_indexes()
    made = await asyncio.gather(*(store.workspaces.ensure_personal("u1", "Ada's workspace") for _ in range(8)))
    assert len({workspace.id for workspace in made}) == 1
    assert await store.db["workspaces"].count_documents({"personal_for": "u1"}) == 1


@pytest.mark.record_store
@pytest.mark.component
async def test_team_organizations_do_not_collide_on_having_no_personal_user(store: Store):
    await store.workspaces.ensure_indexes()
    await store.workspaces.insert(Workspace(id="workspace_a", name="A", created_by="u1"))
    await store.workspaces.insert(Workspace(id="workspace_b", name="B", created_by="u1"))
    assert len(await store.workspaces.get_many(["workspace_a", "workspace_b"])) == 2
