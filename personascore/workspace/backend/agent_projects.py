# pyright: strict
"""The agent's project picker returns only projects reached by its owner-approved connection."""

from fastapi import APIRouter, Depends, HTTPException, Request

from personascore.general.backend.api.public_contract import Cursor, Limit, Page, PublicRoute, require
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.references import target
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.references import addressed, bind_scope
from personascore.ontology.backend.scope import OrgScope
from personascore.ontology.backend.sids import SidKind
from personascore.workspace.backend.public import list_projects
from personascore.workspace.backend.routes import project_out
from personascore.workspace.backend.schemas import ProjectOut

router = APIRouter(route_class=PublicRoute)


@router.get("/agent/projects/{org_id}")
async def accessible_projects(
    *,
    org_id: str,
    request: Request,
    key: KeyInfo = Depends(require("read")),
    store: Store = Depends(get_store),
    cursor: Cursor = None,
    limit: Limit = 50,
) -> Page[ProjectOut]:
    """A single-project grant can discover its own project without enumerating siblings."""
    scope = OrgScope(key.org_id)
    if await target(store, scope, SidKind.workspace, org_id) != key.org_id:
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
    items = (
        [await addressed(store, scope, SidKind.project, project_out(project))]
        if project and (cursor is None or project.id > cursor)
        else []
    )
    return Page(items=items, next_cursor=None)
