"""The projects repository: storage shape, and that every read and write stays inside the scope it was given."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Product, Project
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope

A, B = WorkspaceScope("workspace_a"), WorkspaceScope("workspace_b")


def _project(project_id: str, workspace_id: str = "workspace_a", name: str = "Acme") -> Project:
    return Project(id=project_id, workspace_id=workspace_id, name=name, created_by="u1")


@pytest.mark.unit
def test_a_project_knows_its_scope():
    assert _project("proj_1").scope == ProjectScope(workspace_id="workspace_a", project_id="proj_1")


@pytest.mark.unit
def test_project_ids_and_org_ids_are_checked_by_kind():
    with pytest.raises(ValidationError):
        _project("workspace_1")
    with pytest.raises(ValidationError):
        _project("proj_1", workspace_id="proj_2")
    with pytest.raises(ValidationError):
        _project("proj_1", name="")


@pytest.mark.record_store
@pytest.mark.component
async def test_a_project_is_stored_under_its_id_with_its_organization(store: Store):
    project = Project(
        id="proj_1",
        workspace_id="workspace_a",
        name="Acme",
        product=Product(url="https://acme.example", description="B"),
        created_by="u1",
    )
    await store.projects.insert(A, project)
    # The id is the document's `_id`: stored under `id` instead, MongoDB would mint its own `_id` and every lookup
    # by id would miss.
    doc = await store.db["projects"].find_one({"_id": "proj_1"})
    assert doc is not None
    assert "id" not in doc
    assert doc["workspace_id"] == "workspace_a"
    assert doc["product"] == {"url": "https://acme.example", "description": "B", "category": "", "alternatives": []}
    assert await store.projects.get(A, "proj_1") == project


@pytest.mark.record_store
@pytest.mark.component
async def test_a_project_cannot_be_written_into_another_organizations_scope(store: Store):
    with pytest.raises(ValueError, match="workspace_a, not the scope's workspace_b"):
        await store.projects.insert(B, _project("proj_1", workspace_id="workspace_a"))
    assert await store.db["projects"].count_documents({}) == 0


@pytest.mark.record_store
@pytest.mark.component
async def test_reads_see_only_the_scopes_own_projects(store: Store):
    await store.projects.ensure_indexes()
    await store.projects.insert(A, _project("proj_a1", name="First"))
    await asyncio.sleep(0.002)  # created_at has millisecond precision in MongoDB
    await store.projects.insert(A, _project("proj_a2", name="Second"))
    await store.projects.insert(B, _project("proj_b1", workspace_id="workspace_b"))

    # Newest first within the workspace; the other workspace's project never appears.
    assert [p.id for p in await store.projects.list(A)] == ["proj_a2", "proj_a1"]
    assert [p.id for p in await store.projects.list(B)] == ["proj_b1"]
    assert await store.projects.count(A) == 2
    assert await store.projects.count(WorkspaceScope("workspace_none")) == 0

    # A real id asked for through the wrong workspace is the same as an id that does not exist.
    assert await store.projects.get(B, "proj_a1") is None
    assert await store.projects.get(A, "proj_missing") is None


@pytest.mark.record_store
@pytest.mark.component
async def test_locate_finds_a_project_in_any_organization(store: Store):
    await store.projects.insert(B, _project("proj_b1", workspace_id="workspace_b"))
    located = await store.projects.locate("proj_b1")
    assert located is not None
    assert located.workspace_id == "workspace_b"
    assert await store.projects.locate("proj_missing") is None


@pytest.mark.record_store
@pytest.mark.component
async def test_a_product_description_is_replaced_only_within_the_organization(store: Store):
    project = Project(
        id="proj_1", workspace_id="workspace_a", name="Acme", product=Product(description="Old."), created_by="u1"
    )
    await store.projects.insert(A, project)
    described = Product(url="https://acme.example", description="New.", category="onboarding", alternatives=["Appcues"])
    # Another workspace's scope finds nothing to change.
    assert await store.projects.set_product(WorkspaceScope("workspace_b"), "proj_1", described) is None
    unchanged = await store.projects.get(A, "proj_1")
    assert unchanged is not None and unchanged.product == Product(description="Old.")
    saved = await store.projects.set_product(A, "proj_1", described)
    assert saved is not None and saved.product == described and saved.name == "Acme"
