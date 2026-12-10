"""Tenant scopes: the filters that keep a query inside one organization or one project."""

from __future__ import annotations

import dataclasses

import pytest

from personascore.ontology.backend.scope import OrgScope, ProjectScope

pytestmark = pytest.mark.unit


def test_an_organization_scope_filters_by_organization():
    assert OrgScope("org_a").filter() == {"org_id": "org_a"}


def test_a_project_scope_filters_by_both_ids():
    scope = ProjectScope(org_id="org_a", project_id="proj_1")
    # Both, so a document filed under the wrong organization matches nothing instead of leaking.
    assert scope.filter() == {"org_id": "org_a", "project_id": "proj_1"}
    assert scope.org == OrgScope("org_a")


def test_a_scope_cannot_be_repointed_after_it_is_built():
    scope = ProjectScope(org_id="org_a", project_id="proj_1")
    with pytest.raises(dataclasses.FrozenInstanceError):
        scope.org_id = "org_b"  # pyright: ignore[reportAttributeAccessIssue]
