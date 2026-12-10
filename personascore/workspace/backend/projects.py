# pyright: strict
"""Creating projects: the rules the route applies, kept apart from HTTP so they can be tested directly."""

from __future__ import annotations

from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Product, Project
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.workspace.backend.schemas import ProjectCreate


class ProjectCapReachedError(Exception):
    """The workspace already holds as many projects as it may."""


async def create_project(
    store: Store, settings: Settings, scope: WorkspaceScope, user_id: str, body: ProjectCreate
) -> Project:
    """Create a project in the scope's workspace and announce it to the project's event stream.

    Raises ProjectCapReachedError at the workspace's project cap. The count and the insert are two steps, so two
    requests racing at the cap could both pass; the cap bounds spend rather than guarding an invariant, so one
    project over it is acceptable and not worth a transaction.
    """
    if await store.projects.count(scope) >= settings.max_projects_per_workspace:
        raise ProjectCapReachedError
    project = Project(
        id=new_id("proj"),
        workspace_id=scope.workspace_id,
        name=body.name,
        product=Product.model_validate(body.product.model_dump()),
        created_by=user_id,
    )
    await store.projects.insert(scope, project)
    # The first event in the project's log, so a browser that opens the project's stream starts from sequence 1.
    await store.events.append(project.id, ["project"])
    return project
