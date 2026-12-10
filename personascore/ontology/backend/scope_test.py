"""Tenant scopes: the filters that keep a query inside one workspace or one project."""

from __future__ import annotations

import dataclasses

import pytest

from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope

pytestmark = pytest.mark.unit


def test_an_organization_scope_filters_by_organization():
    assert WorkspaceScope("workspace_a").filter() == {"workspace_id": "workspace_a"}


def test_a_project_scope_filters_by_both_ids():
    scope = ProjectScope(workspace_id="workspace_a", project_id="proj_1")
    # Both, so a document filed under the wrong workspace matches nothing instead of leaking.
    assert scope.filter() == {"workspace_id": "workspace_a", "project_id": "proj_1"}
    assert scope.workspace == WorkspaceScope("workspace_a")


def test_a_scope_cannot_be_repointed_after_it_is_built():
    scope = ProjectScope(workspace_id="workspace_a", project_id="proj_1")
    with pytest.raises(dataclasses.FrozenInstanceError):
        scope.workspace_id = "workspace_b"  # pyright: ignore[reportAttributeAccessIssue]
