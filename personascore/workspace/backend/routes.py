# pyright: strict
"""The workspace API: who the caller is, the organizations they belong to, and those organizations' projects.

The module owns its router; `personascore.general.backend.api.app` only mounts it. Every route that touches a tenant's
data takes its organization or project through a tenancy dependency, which has already checked the caller's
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
from personascore.general.backend.tenancy.scope import OrgAccess, ensure_personal_org, load_org, load_project
from personascore.general.backend.work.jobs import JobRefusedError
from personascore.ontology.backend.enums import JobKind, MemberRole
from personascore.ontology.backend.scope import OrgScope
from personascore.ontology.backend.sids import SidKind
from personascore.workspace.backend.analysis import start_analysis
from personascore.workspace.backend.projects import ProjectCapReachedError, create_project
from personascore.workspace.backend.schemas import (
    AddressIdentity,
    AnalysisCreate,
    MeOut,
    OrgOut,
    ProductAnalysisOut,
    ProductOut,
    ProductSetupOut,
    ProductUpdate,
    ProjectAddress,
    ProjectCreate,
    ProjectOut,
)

router = APIRouter(prefix="/api", tags=["workspace"])


def product_out(product: Product) -> ProductOut:
    """A project's product description as the API sends it."""
    return ProductOut(url=product.url, brief=product.brief, category=product.category, alternatives=product.alternatives)


def analysis_out(analysis: ProductAnalysis) -> ProductAnalysisOut:
    """A stored reading of the product's website as the API sends it."""
    return ProductAnalysisOut(
        id=analysis.id,
        created_at=analysis.created_at,
        url=analysis.url,
        brief=analysis.brief,
        category=analysis.category,
        alternatives=analysis.alternatives,
    )


def project_out(project: Project) -> ProjectOut:
    """A stored project as the API sends it."""
    return ProjectOut(
        id=project.id,
        org_id=project.org_id,
        name=project.name,
        product=product_out(project.product),
        created_by=project.created_by,
        created_at=project.created_at,
    )


@router.get("/me", response_model=MeOut)
async def me(
    user: User = Depends(current_user), store: Store = Depends(get_store), settings: Settings = Depends(get_settings)
) -> MeOut:
    """The signed-in user and their organizations. Creates the personal organization on a user's first call."""
    if user.connection:
        # A delegated session must never discover the approver's other workspaces or bootstrap a personal one.
        scope = OrgScope(user.connection.org_id)
        org = await store.orgs.get(scope.org_id)
        if not org:
            raise HTTPException(404, "Workspace not found.")
        workspace = await addressed(
            store,
            scope,
            SidKind.workspace,
            OrgOut(
                id=org.id,
                name=org.name,
                role=MemberRole.owner if "team" in user.connection.grants else MemberRole.member,
                manage_api_keys="credentials" in user.connection.grants,
                personal=False,
            ),
        )
        return MeOut(uid=user.connection.id, name=user.name, orgs=[workspace])
    personal = await ensure_personal_org(user, store, settings)
    memberships = await store.memberships.for_user(user.uid)
    orgs = {org.id: org for org in await store.orgs.get_many([m.org_id for m in memberships])}
    out = [
        await addressed(
            store,
            OrgScope(org.id),
            SidKind.workspace,
            OrgOut(
                id=org.id,
                name=org.name,
                role=m.role,
                manage_api_keys=m.role == "owner",
                personal=org.personal_for == user.uid,
            ),
        )
        for m in memberships
        # A membership whose organization has gone is skipped rather than failing the whole response.
        if (org := orgs.get(m.org_id)) is not None
    ]
    # The personal organization first: it is where a new account lands. sorted is stable, so the rest keep the
    # order the user joined them in.
    out.sort(key=lambda o: o.id != personal.id)
    return MeOut(uid=user.uid, email=user.email, name=user.name, orgs=out)


@router.get("/orgs/{org_id}/projects", response_model=list[ProjectOut])
async def list_projects(
    access: OrgAccess = Depends(load_org), user: User = Depends(current_user), store: Store = Depends(get_store)
) -> list[ProjectOut]:
    """The organization's projects, newest first."""
    if user.connection and user.connection.project_id:
        selected = await store.projects.get(access.scope, user.connection.project_id)
        projects = [selected] if selected else []
    else:
        projects = await store.projects.list(access.scope)
    return [await addressed(store, access.scope, SidKind.project, project_out(p)) for p in projects]


@router.post("/orgs/{org_id}/projects", response_model=ProjectOut, status_code=201)
async def post_project(
    body: ProjectCreate,
    access: OrgAccess = Depends(load_org),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> ProjectOut:
    """Create a project in the organization. Any member may; 409 once the organization is at its project cap."""
    try:
        project = await create_project(store, settings, access.scope, user.uid, body)
    except ProjectCapReachedError as e:
        raise HTTPException(
            409, f"This workspace already has {settings.max_projects_per_org} projects, the most it can hold."
        ) from e
    return await addressed(store, project.scope, SidKind.project, project_out(project))


@router.get("/projects/{project_id}", response_model=ProjectOut)
async def get_project(project: Project = Depends(load_project), store: Store = Depends(get_store)) -> ProjectOut:
    """One project, for a member of its organization."""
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
async def put_product(
    body: ProductUpdate, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> ProjectOut:
    """Replace the project's product description with what the form holds. Any member may."""
    # Each alternative once, whatever its capitals, in the order given.
    alternatives = list({name.casefold(): name for name in reversed(body.alternatives)}.values())[::-1]
    product = Product(url=body.url, brief=body.brief, category=body.category, alternatives=alternatives)
    saved = await store.projects.set_product(OrgScope(org_id=project.org_id), project.id, product)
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
        return job_out(await start_analysis(store, settings, project, user.uid, body.url))
    except JobRefusedError as e:
        raise HTTPException(409, str(e)) from e


_ADDRESS_RESOURCES = {
    "persona": SidKind.persona,
    "committee": SidKind.committee,
    "card": SidKind.scorecard,
    "run": SidKind.run,
    "loop": SidKind.loop,
    "baseline": SidKind.run,
}


@router.get("/orgs/{org_id}/address")
async def org_address(access: OrgAccess = Depends(load_org), store: Store = Depends(get_store)) -> AddressIdentity:
    """Canonicalize a workspace address only for its members."""
    org = access.org
    return AddressIdentity(id=org.id, segment=await reference(store, access.scope, SidKind.workspace, org.id))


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
