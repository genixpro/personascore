"""Tenancy: who may reach which workspace and project.

The rule under test: a scope is handed out only to a member, and a non-member gets exactly the answer a missing id
gets, so nothing reveals that another tenant's data exists.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from personascore.conftest import PROJECT_ID, USER_ID, WORKSPACE_ID
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.workspaces import Workspace
from personascore.general.backend.tenancy.auth import User
from personascore.general.backend.tenancy.scope import (
    NOT_FOUND_PROJECT,
    WORKSPACE_NOT_FOUND,
    ensure_personal_workspace,
    load_project,
    load_project_access,
    load_workspace,
)
from personascore.ontology.backend.enums import MemberRole
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope

pytestmark = [pytest.mark.record_store, pytest.mark.component]

MEMBER = User(user_id=USER_ID, email="t@example.com")
OUTSIDER = User(user_id="user_outsider", email="o@example.com")


async def _refusal(call) -> HTTPException:
    with pytest.raises(HTTPException) as refused:
        await call
    return refused.value


async def test_a_member_gets_their_organization_and_its_scope(store: Store, workspace: Workspace):
    access = await load_workspace(WORKSPACE_ID, MEMBER, store)
    assert access.workspace == workspace
    assert access.membership.role == MemberRole.owner
    assert access.scope == WorkspaceScope(WORKSPACE_ID)


async def test_another_users_organization_looks_exactly_like_a_missing_one(store: Store, workspace: Workspace):
    outsider = await _refusal(load_workspace(WORKSPACE_ID, OUTSIDER, store))
    missing = await _refusal(load_workspace("workspace_missing", MEMBER, store))
    assert (outsider.status_code, outsider.detail) == (missing.status_code, missing.detail) == (404, WORKSPACE_NOT_FOUND)


async def test_a_membership_of_a_deleted_organization_gives_no_access(store: Store):
    await store.memberships.add("workspace_gone", USER_ID, MemberRole.owner)
    refused = await _refusal(load_workspace("workspace_gone", MEMBER, store))
    assert refused.status_code == 404


async def test_a_member_gets_the_project_and_its_scope(store: Store, project: Project):
    assert await load_project(PROJECT_ID, Request({"type": "http", "path_params": {}}), MEMBER, store) == project
    access = await load_project_access(PROJECT_ID, MEMBER, store)
    assert access.project == project
    assert access.membership.user_id == USER_ID
    assert access.scope == ProjectScope(workspace_id=WORKSPACE_ID, project_id=PROJECT_ID)


async def test_another_organizations_project_looks_exactly_like_a_missing_one(store: Store, project: Project):
    outsider = await _refusal(load_project(PROJECT_ID, Request({"type": "http", "path_params": {}}), OUTSIDER, store))
    missing = await _refusal(load_project("proj_missing", Request({"type": "http", "path_params": {}}), MEMBER, store))
    assert (outsider.status_code, outsider.detail) == (missing.status_code, missing.detail) == (404, NOT_FOUND_PROJECT)


async def test_membership_of_one_organization_does_not_open_anothers_project(store: Store, project: Project):
    # The outsider is a real user with a workspace of their own; that must not help.
    theirs = await ensure_personal_workspace(OUTSIDER, store)
    assert (await load_workspace(theirs.id, OUTSIDER, store)).workspace == theirs
    refused = await _refusal(load_project(PROJECT_ID, Request({"type": "http", "path_params": {}}), OUTSIDER, store))
    assert refused.status_code == 404


async def test_access_ends_when_the_membership_is_removed(store: Store, project: Project):
    await store.db["memberships"].delete_many({"user_id": USER_ID})
    refused = await _refusal(load_project(PROJECT_ID, Request({"type": "http", "path_params": {}}), MEMBER, store))
    assert refused.status_code == 404


async def test_the_personal_organization_is_made_once_with_its_user_as_owner(store: Store):
    await store.ensure_indexes()
    user = User(user_id="user_new", email="ada@example.com", name="Ada Lovelace")
    first = await ensure_personal_workspace(user, store)
    assert first.name == "Ada Lovelace's workspace"
    assert first.personal_for == "user_new"
    again = await ensure_personal_workspace(user, store)
    assert again == first
    memberships = await store.memberships.for_user("user_new")
    assert [(m.workspace_id, m.role) for m in memberships] == [(first.id, MemberRole.owner)]
