# pyright: strict
"""The workspace API: who the caller is, the workspaces they belong to, and those workspaces' projects.

The module owns its router; `personascore.general.backend.api.app` only mounts it. Every route that touches a tenant's
data takes its workspace or project through a tenancy dependency, which has already checked the caller's
membership (personascore/general/backend/tenancy/scope.py).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from personascore.general.backend.api.schemas import JobOut, job_out
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Product, Project
from personascore.general.backend.store.references import address_target, reference
from personascore.general.backend.store.suggestions import ProductAnalysis
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.references import addressed
from personascore.general.backend.tenancy.scope import (
    WorkspaceAccess,
    ensure_personal_workspace,
    load_project,
    load_workspace,
)
from personascore.general.backend.work.jobs import JobRefusedError
from personascore.ontology.backend.enums import JobKind, MemberRole
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.sids import SidKind
from personascore.workspace.backend.analysis import start_analysis
from personascore.workspace.backend.projects import ProjectCapReachedError, create_project
from personascore.workspace.backend.schemas import (
    AddressIdentity,
    AnalysisCreate,
    MeOut,
    ProductAnalysisOut,
    ProductOut,
    ProductSetupOut,
    ProductUpdate,
    ProjectAddress,
    ProjectCreate,
    ProjectOut,
    WorkspaceOut,
)

router = APIRouter(prefix="/api", tags=["workspace"])


def product_out(product: Product) -> ProductOut:
    """A project's product description as the API sends it."""
    return ProductOut.model_validate(product.model_dump())


def analysis_out(analysis: ProductAnalysis) -> ProductAnalysisOut:
    """A stored reading of the product's website as the API sends it."""
    return ProductAnalysisOut(
        id=analysis.id,
        created_at=analysis.created_at,
        url=analysis.url,
        description=analysis.description,
        category=analysis.category,
        alternatives=analysis.alternatives,
    )


def project_out(project: Project) -> ProjectOut:
    """A stored project as the API sends it."""
    return ProjectOut(
        id=project.id,
        workspace_id=project.workspace_id,
        name=project.name,
        product=product_out(project.product),
        created_by=project.created_by,
        created_at=project.created_at,
    )


@router.get("/me", response_model=MeOut)
async def me(
    user: User = Depends(current_user), store: Store = Depends(get_store), settings: Settings = Depends(get_settings)
) -> MeOut:
    """The signed-in user and their workspaces. Creates the personal workspace on a user's first call."""
    if user.connection:
        # A delegated session must never discover the approver's other workspaces or bootstrap a personal one.
        scope = WorkspaceScope(user.connection.workspace_id)
        workspace_record = await store.workspaces.get(scope.workspace_id)
        if not workspace_record:
            raise HTTPException(404, "Workspace not found.")
        workspace = await addressed(
            store,
            scope,
            SidKind.workspace,
            WorkspaceOut(
                id=workspace_record.id,
                name=workspace_record.name,
                role=MemberRole.owner if "team" in user.connection.grants else MemberRole.member,
                manage_api_keys="credentials" in user.connection.grants,
                personal=False,
            ),
        )
        return MeOut(user_id=user.connection.id, name=user.name, workspaces=[workspace])
    personal = await ensure_personal_workspace(user, store, settings)
    memberships = await store.memberships.for_user(user.user_id)
    workspaces = {
        workspace_record.id: workspace_record
        for workspace_record in await store.workspaces.get_many([m.workspace_id for m in memberships])
    }
    out = [
        await addressed(
            store,
            WorkspaceScope(workspace_record.id),
            SidKind.workspace,
            WorkspaceOut(
                id=workspace_record.id,
                name=workspace_record.name,
                role=m.role,
                manage_api_keys=m.role == "owner",
                personal=workspace_record.personal_for == user.user_id,
            ),
        )
        for m in memberships
        # A membership whose workspace has gone is skipped rather than failing the whole response.
        if (workspace_record := workspaces.get(m.workspace_id)) is not None
    ]
    # The personal workspace first: it is where a new account lands. sorted is stable, so the rest keep the
    # order the user joined them in.
    out.sort(key=lambda o: o.id != personal.id)
    return MeOut(user_id=user.user_id, email=user.email, name=user.name, workspaces=out)


@router.get("/workspaces/{workspace_id}/projects", response_model=list[ProjectOut])
async def list_projects(
    access: WorkspaceAccess = Depends(load_workspace), user: User = Depends(current_user), store: Store = Depends(get_store)
) -> list[ProjectOut]:
    """The workspace's projects, newest first."""
    if user.connection and user.connection.project_id:
        selected = await store.projects.get(access.scope, user.connection.project_id)
        projects = [selected] if selected else []
    else:
        projects = await store.projects.list(access.scope)
    return [await addressed(store, access.scope, SidKind.project, project_out(p)) for p in projects]


@router.post("/workspaces/{workspace_id}/projects", response_model=ProjectOut, status_code=201)
async def post_project(
    body: ProjectCreate,
    access: WorkspaceAccess = Depends(load_workspace),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> ProjectOut:
    """Create a project in the workspace. Any member may; 409 once the workspace is at its project cap."""
    try:
        project = await create_project(store, settings, access.scope, user.user_id, body)
    except ProjectCapReachedError as e:
        raise HTTPException(
            409, f"This workspace already has {settings.max_projects_per_workspace} projects, the most it can hold."
        ) from e
    return await addressed(store, project.scope, SidKind.project, project_out(project))


@router.get("/projects/{project_id}", response_model=ProjectOut)
async def get_project(project: Project = Depends(load_project), store: Store = Depends(get_store)) -> ProjectOut:
    """One project, for a member of its workspace."""
    return await addressed(store, project.scope, SidKind.project, project_out(project))


@router.get("/projects/{project_id}/product", response_model=ProductSetupOut)
async def get_product(project: Project = Depends(load_project), store: Store = Depends(get_store)) -> ProductSetupOut:
    """The project's product description, with what the newest reading of its website proposed and that reading's job."""
    scope = project.scope
    analysis = await store.product_analyses.latest(scope)
    job = await store.jobs.latest_for(scope, JobKind.product_analysis, project.id)
    return ProductSetupOut(
        product=product_out(project.product),
        analysis=analysis_out(analysis) if analysis else None,
        analysis_job=job_out(job) if job else None,
    )


@router.put("/projects/{project_id}/product", response_model=ProjectOut)
async def replace_product(
    body: ProductUpdate, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> ProjectOut:
    """Replace the project's product description with what the form holds. Any member may."""
    # Each alternative once, whatever its capitals, in the order given.
    alternatives = list({name.casefold(): name for name in reversed(body.product.alternatives)}.values())[::-1]
    product = Product.model_validate(body.product.model_dump() | {"alternatives": alternatives})
    saved = await store.projects.set_product(WorkspaceScope(workspace_id=project.workspace_id), project.id, product)
    if saved is None:
        raise HTTPException(404, "That project was not found.")
    await store.events.append(project.id, ["project"])
    return await addressed(store, saved.scope, SidKind.project, project_out(saved))


@router.post("/projects/{project_id}/product/analysis", response_model=JobOut, status_code=201)
async def post_analysis(
    body: AnalysisCreate,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobOut:
    """Start reading a website to propose the product's description. Any member may.

    409 with the reason when there is no public address to read, a reading is already under way, or the workspace
    has used the day's readings. The reading changes nothing by itself: its proposal is on GET .../product.
    """
    try:
        return job_out(await start_analysis(store, settings, project, user.user_id, body.url))
    except JobRefusedError as e:
        raise HTTPException(409, str(e)) from e


_ADDRESS_RESOURCES = {
    "persona": SidKind.persona,
    "committee": SidKind.committee,
    "card": SidKind.scorecard,
    "run": SidKind.run,
    "improvement": SidKind.improvement,
    "starting": SidKind.run,
}


@router.get("/workspaces/{workspace_id}/address")
async def workspace_address(
    access: WorkspaceAccess = Depends(load_workspace), store: Store = Depends(get_store)
) -> AddressIdentity:
    """Canonicalize a workspace address only for its members."""
    workspace_record = access.workspace
    return AddressIdentity(
        id=workspace_record.id, segment=await reference(store, access.scope, SidKind.workspace, workspace_record.id)
    )


@router.get("/projects/{project_id}/address")
async def project_address(
    request: Request, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> ProjectAddress:
    """Resolve address components for a project's page, including its optional filters."""
    scope = project.scope
    project_slug = await reference(store, scope, SidKind.project, project.id)
    resources: dict[str, AddressIdentity] = {}
    for key, kind in _ADDRESS_RESOURCES.items():
        value = request.query_params.get(key)
        if value and (entry := await address_target(store, scope, kind, value)):
            resources[key] = AddressIdentity(id=entry[0], segment=entry[1])
    return ProjectAddress(project=AddressIdentity(id=project.id, segment=project_slug), resources=resources)
