# pyright: strict
"""The agent's project picker returns only projects reached by its owner-approved connection."""

from fastapi import APIRouter, Depends, HTTPException, Request

from personascore.general.backend.api.public_contract import Cursor, Limit, Page, PublicRoute, require
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.references import target
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.references import bind_scope
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.sids import SidKind
from personascore.workspace.backend.public import list_projects, listed_project
from personascore.workspace.backend.schemas import PublicProjectOut

router = APIRouter(route_class=PublicRoute)


@router.get("/agent/projects/{workspace_slug}")
async def accessible_projects(
    *,
    workspace_slug: str,
    request: Request,
    key: KeyInfo = Depends(require("read")),
    store: Store = Depends(get_store),
    cursor: Cursor = None,
    limit: Limit = 50,
) -> Page[PublicProjectOut]:
    """A single-project grant can discover its own project without enumerating siblings."""
    scope = WorkspaceScope(key.workspace_id)
    if await store.sids.resolve(scope, SidKind.workspace, workspace_slug) != key.workspace_id:
        raise HTTPException(404, "Workspace not found.")
    bind_scope(request, store, scope)
    if cursor is not None:
        cursor = await target(store, scope, SidKind.project, cursor)
        if cursor is None:
            raise HTTPException(422, "Invalid page cursor.")
    # A limited connection returns only its own project even if a cursor is supplied.
    if key.project_id is None:
        return await list_projects(scope=scope, store=store, cursor=cursor, limit=limit)
    project = await store.projects.get(scope, key.project_id)
    items = [await listed_project(store, scope, project)] if project and (cursor is None or project.id > cursor) else []
    return Page(items=items, next_cursor=None)
