# pyright: strict
"""Version-one workspace operations available to customer integrations."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from personascore.general.backend.api.public_contract import (
    ERROR_RESPONSES,
    Cursor,
    Limit,
    Page,
    PublicRoute,
    RetryId,
    once,
    require,
)
from personascore.general.backend.api.schemas import JobOut
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import target
from personascore.general.backend.tenancy.api_keys import key_project, service_key
from personascore.general.backend.tenancy.auth import User, get_store
from personascore.general.backend.tenancy.references import addressed, bind_scope
from personascore.ontology.backend.scope import OrgScope
from personascore.ontology.backend.sids import SidKind
from personascore.workspace.backend import routes
from personascore.workspace.backend.projects import ProjectCapReachedError, create_project
from personascore.workspace.backend.schemas import AnalysisCreate, ProductSetupOut, ProductUpdate, ProjectCreate, ProjectOut

router = APIRouter(prefix="/api/v1", tags=["workspace"], responses=ERROR_RESPONSES, route_class=PublicRoute)


@router.get(
    "/projects/{project_id}",
    operation_id="get_project",
    dependencies=[Depends(require("read"))],
)
async def get_project(project: Project = Depends(key_project), store: Store = Depends(get_store)) -> ProjectOut:
    """Read a project and its product description. Requires read permission."""
    return await routes.get_project(project=project, store=store)


@router.get(
    "/projects/{project_id}/product",
    operation_id="get_product",
    dependencies=[Depends(require("read"))],
)
async def get_product(project: Project = Depends(key_project), store: Store = Depends(get_store)) -> ProductSetupOut:
    """Read the product brief and the latest proposed analysis. Requires read permission."""
    return await routes.get_product(project=project, store=store)


@router.put(
    "/projects/{project_id}/product",
    operation_id="put_product",
    dependencies=[Depends(require("write"))],
)
async def put_product(
    body: ProductUpdate, project: Project = Depends(key_project), store: Store = Depends(get_store)
) -> ProjectOut:
    """Replace the product brief and its alternatives. Requires write permission."""
    return await routes.put_product(body=body, project=project, store=store)


@router.post(
    "/projects/{project_id}/product/analysis",
    operation_id="post_analysis",
    status_code=201,
)
async def post_analysis(
    *,
    request: Request,
    response: Response,
    request_id: RetryId,
    body: AnalysisCreate,
    project: Project = Depends(key_project),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
    key: KeyInfo = Depends(require("run")),
) -> JobOut:
    """Analyze a product website and poll the returned job. Requires run permission."""
    result = await once(
        store,
        key,
        request,
        request_id,
        JobOut,
        start=lambda: routes.post_analysis(
            body=body, project=project, user=User(uid=key.id), store=store, settings=settings
        ),
    )
    response.headers["Location"] = f"/api/v1/projects/{project.id}/jobs/{result.id}"
    return result


async def workspace_scope(
    org_id: str, request: Request, key: KeyInfo = Depends(service_key), store: Store = Depends(get_store)
) -> OrgScope:
    """A project-limited credential cannot enumerate or create sibling projects."""
    scope = OrgScope(key.org_id)
    if key.project_id is not None or await target(store, scope, SidKind.workspace, org_id) != key.org_id:
        raise HTTPException(404, "Workspace not found.")
    request.path_params["org_id"] = key.org_id
    bind_scope(request, store, scope)
    return scope


@router.get("/orgs/{org_id}/projects", operation_id="list_projects", dependencies=[Depends(require("read"))])
async def list_projects(
    scope: OrgScope = Depends(workspace_scope),
    store: Store = Depends(get_store),
    cursor: Cursor = None,
    limit: Limit = 50,
) -> Page[ProjectOut]:
    """List projects accessible to a workspace-wide key. Requires read permission."""
    if cursor is not None:
        cursor = await target(store, scope, SidKind.project, cursor)
        if cursor is None:
            raise HTTPException(422, "Invalid page cursor.")
    projects, next_cursor = await store.projects.page(scope, cursor, limit)
    return Page(
        items=[await addressed(store, scope, SidKind.project, routes.project_out(p)) for p in projects],
        next_cursor=next_cursor,
    )


@router.post("/orgs/{org_id}/projects", operation_id="create_project", status_code=201)
async def new_project(
    *,
    scope: OrgScope = Depends(workspace_scope),
    body: ProjectCreate,
    request: Request,
    request_id: RetryId,
    key: KeyInfo = Depends(require("create_projects")),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> ProjectOut:
    """Create a project with a workspace-wide key. Requires create_projects permission."""

    async def start() -> ProjectOut:
        try:
            project = await create_project(store, settings, scope, key.id, body)
            return await addressed(store, scope, SidKind.project, routes.project_out(project))
        except ProjectCapReachedError as error:
            raise HTTPException(409, "This workspace has reached its project limit.") from error

    return await once(store, key, request, request_id, ProjectOut, start=start)
