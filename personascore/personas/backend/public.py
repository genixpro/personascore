# pyright: strict
"""Version-one personas operations available to customer integrations."""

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
    require_quote,
)
from personascore.general.backend.api.schemas import JobOut
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import target
from personascore.general.backend.tenancy.api_keys import key_project
from personascore.general.backend.tenancy.auth import User, get_store
from personascore.ontology.backend.enums import JobKind
from personascore.ontology.backend.sids import SidKind
from personascore.personas.backend import routes
from personascore.personas.backend.public_schemas import PersonaDetailOut, PersonaOut, v1_detail, v1_persona
from personascore.personas.backend.schemas import PersonaCreate, PersonaSuggestionSetOut

router = APIRouter(prefix="/api/v1", tags=["personas"], responses=ERROR_RESPONSES, route_class=PublicRoute)


@router.get(
    "/projects/{project_id}/personas",
    operation_id="list_personas",
    dependencies=[Depends(require("read"))],
)
async def list_personas(
    project: Project = Depends(key_project), store: Store = Depends(get_store), cursor: Cursor = None, limit: Limit = 50
) -> Page[PersonaOut]:
    """List the project's customer personas. Requires read permission."""
    scope = project.scope
    if cursor is not None:
        cursor = await target(store, scope, SidKind.persona, cursor)
        if cursor is None:
            raise HTTPException(422, "Invalid page cursor.")
    members, next_cursor = await store.personas.page(scope, cursor, limit)
    # Related job and research lookups use the page's storage identities.
    subjects = [p.id for p in members]
    research = await store.research.latest_by_persona(scope, subjects)
    jobs = await store.jobs.latest_by_subject(scope, JobKind.research, subjects)
    characters = await store.jobs.latest_by_subject(scope, JobKind.persona_character, subjects)
    items = [v1_persona(routes.persona_out(p, research.get(p.id), jobs.get(p.id), characters.get(p.id))) for p in members]
    return Page(items=items, next_cursor=next_cursor)


@router.post(
    "/projects/{project_id}/personas",
    operation_id="create_persona",
    status_code=201,
)
async def post_persona(
    *,
    request: Request,
    request_id: RetryId,
    body: PersonaCreate,
    project: Project = Depends(key_project),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
    key: KeyInfo = Depends(require("write")),
) -> PersonaOut:
    """Add a customer persona to the project. Requires write permission."""

    async def create() -> PersonaOut:
        persona = await routes.create_persona_record(body, project, key.id, store, settings)
        return v1_persona(routes.persona_out(persona))

    return await once(
        store,
        key,
        request,
        request_id,
        PersonaOut,
        start=create,
    )


@router.get(
    "/projects/{project_id}/personas/suggestions",
    operation_id="get_persona_suggestions",
    dependencies=[Depends(require("read"))],
)
async def get_suggestions(
    project: Project = Depends(key_project), store: Store = Depends(get_store)
) -> PersonaSuggestionSetOut:
    """Read suggested personas for the current project. Requires read permission."""
    return await routes.get_suggestions(project=project, store=store)


@router.post(
    "/projects/{project_id}/personas/suggestions",
    operation_id="start_persona_suggestions",
    status_code=201,
)
async def post_suggestions(
    *,
    request: Request,
    response: Response,
    request_id: RetryId,
    project: Project = Depends(key_project),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
    key: KeyInfo = Depends(require("run")),
) -> JobOut:
    """Generate persona suggestions from the product brief. Requires run permission."""
    result = await once(
        store,
        key,
        request,
        request_id,
        JobOut,
        start=lambda: routes.post_suggestions(project=project, user=User(user_id=key.id), store=store, settings=settings),
    )
    response.headers["Location"] = f"/api/v1/projects/{project.id}/jobs/{result.id}"
    return result


@router.get(
    "/projects/{project_id}/personas/{persona_id}",
    operation_id="get_persona",
    dependencies=[Depends(require("read"))],
)
async def get_persona(
    persona_id: str, project: Project = Depends(key_project), store: Store = Depends(get_store)
) -> PersonaDetailOut:
    """Read a persona and its latest research. Requires read permission."""
    return v1_detail(await routes.get_persona(persona_id=persona_id, project=project, store=store))


@router.delete(
    "/projects/{project_id}/personas/{persona_id}",
    operation_id="delete_persona",
    status_code=204,
    dependencies=[Depends(require("write"))],
)
async def delete_persona(
    persona_id: str, project: Project = Depends(key_project), store: Store = Depends(get_store)
) -> Response:
    """Delete a persona. Its past evaluations remain available. Requires write permission."""
    return await routes.delete_persona(persona_id=persona_id, project=project, store=store)


@router.post(
    "/projects/{project_id}/personas/{persona_id}/research",
    operation_id="start_persona_research",
    status_code=201,
    dependencies=[Depends(require("run"))],
)
async def post_research(
    *,
    request: Request,
    response: Response,
    request_id: RetryId,
    persona_id: str,
    quote_id: str | None = None,
    project: Project = Depends(key_project),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
    key: KeyInfo = Depends(require("run")),
) -> JobOut:
    """Research one persona. Retrieve grounded findings from the persona after the job finishes. Requires run permission."""
    require_quote(quote_id)
    result = await once(
        store,
        key,
        request,
        request_id,
        JobOut,
        start=lambda: routes.post_research(
            persona_id=persona_id,
            quote_id=quote_id,
            project=project,
            user=User(user_id=key.id),
            store=store,
            settings=settings,
        ),
    )
    response.headers["Location"] = f"/api/v1/projects/{project.id}/jobs/{result.id}"
    return result
