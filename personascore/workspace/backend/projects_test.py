"""Creating a project: what is stored, the event it announces, and the per-organization cap."""

from __future__ import annotations

import pytest

from personascore.conftest import ORG_ID, USER_ID
from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.orgs import Org
from personascore.ontology.backend.scope import OrgScope
from personascore.workspace.backend.projects import ProjectCapReachedError, create_project
from personascore.workspace.backend.schemas import ProjectCreate

pytestmark = [pytest.mark.mongo, pytest.mark.component]

SCOPE = OrgScope(ORG_ID)


async def test_a_project_is_stored_in_the_scopes_organization(store: Store, org: Org):
    body = ProjectCreate(name="Acme onboarding", product_url="https://acme.example", brief="Onboarding for teams.")
    project = await create_project(store, Settings(), SCOPE, USER_ID, body)
    assert project.id.startswith("proj_")
    assert project.org_id == ORG_ID
    assert project.created_by == USER_ID
    assert (project.product.url, project.product.brief) == ("https://acme.example", "Onboarding for teams.")
    assert await store.projects.get(SCOPE, project.id) == project


async def test_creating_a_project_starts_its_event_log(store: Store, org: Org):
    project = await create_project(store, Settings(), SCOPE, USER_ID, ProjectCreate(name="Acme"))
    assert await store.events.latest_seq(project.id) == 1
    (event,) = await store.events.since(project.id, after=0, limit=10)
    assert event["topics"] == ["project"]


async def test_the_cap_counts_only_the_organizations_own_projects(store: Store, org: Org):
    settings = Settings(max_projects_per_org=2)
    other = OrgScope("org_other")
    for name in ("One", "Two"):
        await create_project(store, settings, other, "user_other", ProjectCreate(name=name))
    # The other organization being full does not stop this one.
    await create_project(store, settings, SCOPE, USER_ID, ProjectCreate(name="First"))
    await create_project(store, settings, SCOPE, USER_ID, ProjectCreate(name="Second"))
    with pytest.raises(ProjectCapReachedError):
        await create_project(store, settings, SCOPE, USER_ID, ProjectCreate(name="Third"))
    assert await store.projects.count(SCOPE) == 2
