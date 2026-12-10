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
from personascore.general.backend.store.references import reference, target
from personascore.general.backend.tenancy.api_keys import key_project, service_key
from personascore.general.backend.tenancy.auth import User, get_store
from personascore.general.backend.tenancy.references import addressed, bind_scope
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.sids import SidKind
from personascore.workspace.backend import routes
from personascore.workspace.backend.projects import ProjectCapReachedError, create_project
from personascore.workspace.backend.schemas import (
    AnalysisCreate,
    ProductSetupOut,
    ProductUpdate,
    ProjectCreate,
    ProjectOut,
    PublicProjectOut,
)

router = APIRouter(prefix="/api/v1", tags=["workspace"], responses=ERROR_RESPONSES, route_class=PublicRoute)


async def public_project_out(store: Store, scope: WorkspaceScope, project: ProjectOut) -> PublicProjectOut:
    """Present a project with the workspace slug used by public callers."""
    workspace_slug = await reference(store, scope, SidKind.workspace, scope.workspace_id)
    return PublicProjectOut(**project.model_dump(exclude={"workspace_id"}), workspace_slug=workspace_slug)


@router.get(
    "/projects/{project_id}",
    operation_id="get_project",
    dependencies=[Depends(require("read"))],
)
async def get_project(project: Project = Depends(key_project), store: Store = Depends(get_store)) -> PublicProjectOut:
    """Read a project and its product description. Requires read permission."""
    result = await routes.get_project(project=project, store=store)
    return await public_project_out(store, project.scope.workspace, result)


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
    operation_id="replace_product",
    dependencies=[Depends(require("write"))],
)
async def replace_product(
    body: ProductUpdate, project: Project = Depends(key_project), store: Store = Depends(get_store)
) -> PublicProjectOut:
    """Replace the product brief and its alternatives. Requires write permission."""
    result = await routes.replace_product(body=body, project=project, store=store)
    return await public_project_out(store, project.scope.workspace, result)


@router.post(
    "/projects/{project_id}/product/analysis",
    operation_id="start_product_analysis",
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
            body=body, project=project, user=User(user_id=key.id), store=store, settings=settings
        ),
    )
    response.headers["Location"] = f"/api/v1/projects/{project.id}/jobs/{result.id}"
    return result


async def workspace_scope(
    workspace_slug: str, request: Request, key: KeyInfo = Depends(service_key), store: Store = Depends(get_store)
) -> WorkspaceScope:
    """A project-limited credential cannot enumerate or create sibling projects."""
    scope = WorkspaceScope(key.workspace_id)
    if key.project_id is not None or await store.sids.resolve(scope, SidKind.workspace, workspace_slug) != key.workspace_id:
        raise HTTPException(404, "Workspace not found.")
    bind_scope(request, store, scope)
    return scope


async def listed_project(store: Store, scope: WorkspaceScope, project: Project) -> PublicProjectOut:
    """Include the browser address alongside the public project reference."""
    data = await public_project_out(store, scope, routes.project_out(project))
    return await addressed(store, scope, SidKind.project, data)


@router.get("/workspaces/{workspace_slug}/projects", operation_id="list_projects", dependencies=[Depends(require("read"))])
async def list_projects(
    scope: WorkspaceScope = Depends(workspace_scope),
    store: Store = Depends(get_store),
    cursor: Cursor = None,
    limit: Limit = 50,
) -> Page[PublicProjectOut]:
    """List projects accessible to a workspace-wide key. Requires read permission."""
    if cursor is not None:
        cursor = await target(store, scope, SidKind.project, cursor)
        if cursor is None:
            raise HTTPException(422, "Invalid page cursor.")
    projects, next_cursor = await store.projects.page(scope, cursor, limit)
    return Page(
        items=[await listed_project(store, scope, project) for project in projects],
        next_cursor=next_cursor,
    )


@router.post("/workspaces/{workspace_slug}/projects", operation_id="create_project", status_code=201)
async def new_project(
    *,
    scope: WorkspaceScope = Depends(workspace_scope),
    body: ProjectCreate,
    request: Request,
    request_id: RetryId,
    key: KeyInfo = Depends(require("create_projects")),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> PublicProjectOut:
    """Create a project with a workspace-wide key. Requires create_projects permission."""

    async def start() -> PublicProjectOut:
        try:
            project = await create_project(store, settings, scope, key.id, body)
            return await listed_project(store, scope, project)
        except ProjectCapReachedError as error:
            raise HTTPException(409, "This workspace has reached its project limit.") from error

    return await once(store, key, request, request_id, PublicProjectOut, start=start)
