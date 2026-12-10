# pyright: strict
"""Who may reach which tenant: the FastAPI dependencies that turn a path's ids into a checked scope.

Every route that touches a workspace's or a project's data takes one of these instead of reading the id from
the path itself. They are the only places an `WorkspaceScope` or `ProjectScope` is built for a request, and they build
one only after finding the caller's membership, so a handler that has a scope has already been authorised.

A caller who is not a member gets the same 404 as for an id that does not exist: the answer must not reveal that
another tenant's workspace or project is there.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.memberships import Membership
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.workspaces import Workspace, personal_name
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.references import bind_project
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.sids import SidKind, parse_sid

WORKSPACE_NOT_FOUND = "That workspace was not found."
NOT_FOUND_PROJECT = "That project was not found."


@dataclass(frozen=True)
class WorkspaceAccess:
    """A workspace the caller belongs to, with their membership and the scope to query it with."""

    workspace: Workspace
    membership: Membership
    connection: KeyInfo | None = None

    @property
    def scope(self) -> WorkspaceScope:
        """The scope repositories take to read and write this workspace's data."""
        return WorkspaceScope(self.workspace.id)


@dataclass(frozen=True)
class ProjectAccess:
    """A project the caller may work on, with their membership of its workspace."""

    project: Project
    membership: Membership

    @property
    def scope(self) -> ProjectScope:
        """The scope repositories take to read and write this project's data."""
        return self.project.scope


async def ensure_personal_workspace(user: User, store: Store, settings: Settings | None = None) -> Workspace:
    """The caller's personal workspace and their ownership of it, created on first use.

    Called on `/api/me`, the first thing the web app asks for after sign-in, so every account has somewhere to
    create a project. Store the offer on creation so a retry after a configuration change uses the same amount.
    """
    settings = settings or get_settings()
    starter_scores = settings.personal_starter_credits if settings.billing_mode == "prepaid" else None
    while True:
        workspace = await store.workspaces.ensure_personal(
            user.user_id, personal_name(user.email, user.name), starter_scores=starter_scores
        )
        scope = WorkspaceScope(workspace.id)
        if await store.memberships.get(workspace.id, user.user_id):
            return workspace
        # Fund before making the workspace reachable through its membership. The starter ledger key makes retries safe.
        if workspace.personal_starter_credits is not None:
            await store.wallet.open(scope, starter_scores=workspace.personal_starter_credits)
        if await store.teams.bootstrap(scope, user.user_id):
            return workspace


async def load_workspace(
    workspace_id: str, user: User = Depends(current_user), store: Store = Depends(get_store)
) -> WorkspaceAccess:
    """The workspace in the path, if the caller is a member of it; otherwise 404."""
    if guess := parse_sid(workspace_id, SidKind.workspace):
        workspace_id = await store.sids.locate(SidKind.workspace, guess[0]) or ""
    if user.connection and workspace_id != user.connection.workspace_id:
        raise HTTPException(404, WORKSPACE_NOT_FOUND)
    membership = await store.memberships.get(workspace_id, user.user_id)
    if membership is None:
        raise HTTPException(404, WORKSPACE_NOT_FOUND)
    workspace = await store.workspaces.get(workspace_id)
    # A membership whose workspace is gone is treated as no access rather than a server error.
    if workspace is None:
        raise HTTPException(404, WORKSPACE_NOT_FOUND)
    return WorkspaceAccess(workspace=workspace, membership=membership, connection=user.connection)


async def load_project(
    project_id: str, request: Request, user: User = Depends(current_user), store: Store = Depends(get_store)
) -> Project:
    """The project in the path, if the caller is a member of its workspace; otherwise 404.

    Returns the project itself, whose `scope` is what repositories take. Use `load_project_access` when the
    handler also needs the caller's role.
    """
    access = await load_project_access(project_id, user, store)
    await bind_project(request, store, access.scope)
    return access.project


async def load_project_access(
    project_id: str, user: User = Depends(current_user), store: Store = Depends(get_store)
) -> ProjectAccess:
    """The project in the path with the caller's membership of its workspace; otherwise 404."""
    # The one unscoped read in the app: the project's workspace has to be known before membership can be
    # checked. The project is returned to the handler only after the check below passes.
    if guess := parse_sid(project_id, SidKind.project):
        project_id = await store.sids.locate(SidKind.project, guess[0]) or ""
    project = await store.projects.locate(project_id)
    if project is None:
        raise HTTPException(404, NOT_FOUND_PROJECT)
    # The approver's membership in other workspaces does not extend a connection's reach.
    if user.connection and (
        project.workspace_id != user.connection.workspace_id or user.connection.project_id not in (None, project.id)
    ):
        raise HTTPException(404, NOT_FOUND_PROJECT)
    membership = await store.memberships.get(project.workspace_id, user.user_id)
    if membership is None:
        raise HTTPException(404, NOT_FOUND_PROJECT)
    return ProjectAccess(project=project, membership=membership)
