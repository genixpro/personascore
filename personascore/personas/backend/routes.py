# pyright: strict
"""The personas API: a project's personas, adding and removing one, researching one, and suggesting new ones.

The module owns its router; `personascore.general.backend.api.app` only mounts it. Every route takes its project
through `load_project`, which has already checked the caller's membership of the project's workspace.
"""

from __future__ import annotations

from functools import partial

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from personascore.general.backend.api.public_contract import once
from personascore.general.backend.api.schemas import JobOut, job_out
from personascore.general.backend.billing.usage import check_reservation, offer
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.jobs import Job
from personascore.general.backend.store.personas import Persona, PersonaPatch, draft_persona_id
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.research import PersonaResearchReport
from personascore.general.backend.store.wallet import BillingConflictError
from personascore.general.backend.tenancy.agent_access import mcp_connection
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.references import addressed
from personascore.general.backend.tenancy.scope import load_project
from personascore.general.backend.work.jobs import JobRefusedError
from personascore.ontology.backend.enums import JobKind, ResearchModule
from personascore.ontology.backend.sids import SidKind
from personascore.personas.backend.characters import on_creation, request_character
from personascore.personas.backend.personas import PersonaCapReachedError, add_persona, remove_persona
from personascore.personas.backend.research import ResearchRefusedError, research_refusal, start_research
from personascore.personas.backend.schemas import (
    ClaimOut,
    NewPersona,
    PersonaCreate,
    PersonaDetailOut,
    PersonaFavorite,
    PersonaOut,
    PersonaSuggestionOut,
    PersonaSuggestionSetOut,
    ResearchReportOut,
    ResearchSettings,
    SourceOut,
)
from personascore.personas.backend.suggestions import start_suggestions

router = APIRouter(prefix="/api/projects/{project_id}/personas", tags=["personas"])

NOT_FOUND_PERSONA = "That persona was not found."


def persona_out(
    persona: Persona, research: PersonaResearchReport | None = None, job: Job | None = None, character_job: Job | None = None
) -> PersonaOut:
    """A stored persona as the API sends it, with when it was last researched and its newest research run."""
    return PersonaOut(
        id=persona.id,
        project_id=persona.project_id,
        name=persona.name,
        character=persona.character,
        character_job=job_out(character_job) if character_job else None,
        persona_color=persona.persona_color,
        favorited=persona.favorited,
        segment=persona.segment,
        description=persona.description,
        buying_role=persona.buying_role,
        purchase_context=persona.purchase_context,
        default_committee_weight=persona.default_committee_weight,
        research_modules=persona.research_modules,
        created_at=persona.created_at,
        copied_from_listing_id=persona.copied_from_listing_id,
        researched_at=research.created_at if research else None,
        research_job=job_out(job) if job else None,
    )


def research_out(research: PersonaResearchReport) -> ResearchReportOut:
    """Stored research as the API sends it. Each claim's backing is worked out here, from its sources' kinds."""
    return ResearchReportOut(
        id=research.id,
        created_at=research.created_at,
        model=research.model,
        role_confidence=research.role_confidence,
        role_summary=research.role_summary,
        role_source_ids=research.role_source_ids,
        researched_modules=research.researched_modules,
        demographics=research.demographics,
        psychographics=research.psychographics,
        claims=[ClaimOut(**c.model_dump(), backing=research.backing(c)) for c in research.claims],
        # Excerpts stay on the server for now: no screen shows them, and they can be long.
        sources=[SourceOut(id=s.id, url=s.url, domain=s.domain, title=s.title, kind=s.kind) for s in research.sources],
        searches=research.searches,
    )


@router.get("", response_model=list[PersonaOut])
async def list_personas(project: Project = Depends(load_project), store: Store = Depends(get_store)) -> list[PersonaOut]:
    """The project's personas, in the order they were added, each with where its research stands."""
    scope = project.scope
    research = await store.research.latest_by_persona(scope)
    jobs = await store.jobs.latest_by_subject(scope, JobKind.research)
    characters = await store.jobs.latest_by_subject(scope, JobKind.persona_character)
    return [
        await addressed(
            store, scope, SidKind.persona, persona_out(p, research.get(p.id), jobs.get(p.id), characters.get(p.id))
        )
        for p in await store.personas.list(scope)
    ]


# Declared before the routes that take a persona's id, which would otherwise read "suggestions" as one.
@router.get("/suggestions", response_model=PersonaSuggestionSetOut)
async def get_suggestions(
    project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> PersonaSuggestionSetOut:
    """The newest personas suggested for the project, and where the newest suggestion run stands."""
    scope = project.scope
    suggestion_set = await store.persona_suggestion_sets.latest(scope)
    job = await store.jobs.latest_for(scope, JobKind.persona_suggestions, project.id)
    # A candidate the user has added is no longer a suggestion; matching by name is what "already listed" means
    # everywhere else (suggestions.py).
    listed = {p.name.casefold() for p in await store.personas.list(scope)}
    suggestions = [c for c in suggestion_set.suggestions if c.name.casefold() not in listed] if suggestion_set else []
    return PersonaSuggestionSetOut(
        job=job_out(job) if job else None,
        id=suggestion_set.id if suggestion_set else None,
        created_at=suggestion_set.created_at if suggestion_set else None,
        suggestions=[PersonaSuggestionOut(**c.model_dump()) for c in suggestions],
    )


@router.post("/suggestions", response_model=JobOut, status_code=201)
async def post_suggestions(
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobOut:
    """Start a run that proposes personas for the project. Any member may.

    409 with the reason when the product has no description yet, a run is already under way, or the workspace has
    used the day's runs. The suggestions are on GET .../personas/suggestions; adding one is POST .../personas.
    """
    try:
        return job_out(await start_suggestions(store, settings, project, user.user_id))
    except JobRefusedError as e:
        raise HTTPException(409, str(e)) from e


@router.get("/{persona_id}", response_model=PersonaDetailOut)
async def get_persona(
    persona_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> PersonaDetailOut:
    """One persona with its current research and its newest research run. 404 if the project has no such persona."""
    scope = project.scope
    persona = await store.personas.get(scope, persona_id)
    if persona is None:
        raise HTTPException(404, NOT_FOUND_PERSONA)
    research = await store.research.latest_for(scope, persona.id)
    job = await store.jobs.latest_for(scope, JobKind.research, persona.id)
    character = await store.jobs.latest_for(scope, JobKind.persona_character, persona.id)
    out = PersonaDetailOut(
        **persona_out(persona, research, job, character).model_dump(), research=research_out(research) if research else None
    )
    return await addressed(store, scope, SidKind.persona, out)


@router.post("/{persona_id}/research", response_model=JobOut, status_code=201)
async def post_research(
    persona_id: str,
    body: ResearchSettings | None = None,
    *,
    quote_id: str | None = None,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobOut:
    """Start researching a persona on the web, optionally saving new modules with a confirmed quote. Any member may.

    409 with the reason when the persona is already being researched or the workspace has used the day's runs;
    404 if the project has no such persona. The run's progress is on the persona (`research_job`).
    """
    persona = await store.personas.get(project.scope, persona_id)
    if persona is None:
        raise HTTPException(404, NOT_FOUND_PERSONA)
    try:
        return job_out(
            await start_research(
                store, settings, persona, user.user_id, quote_id, research_modules=body.research_modules if body else None
            )
        )
    except (ResearchRefusedError, BillingConflictError) as e:
        raise HTTPException(409, str(e)) from e


@router.post("/wizard", response_model=PersonaOut, status_code=201)
async def post_new_persona(
    body: NewPersona,
    request: Request,
    *,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> PersonaOut:
    """Create and research a persona. Protect agent submissions with the workspace receipt."""
    start = partial(_create_researched_persona, body, project, user, store, settings)
    if connection := mcp_connection.get():
        return await once(store, connection, request, body.request_id, PersonaOut, start=start)
    return await start()


async def _create_researched_persona(
    body: NewPersona,
    project: Project,
    user: User,
    store: Store,
    settings: Settings,
) -> PersonaOut:
    """Create a persona from the wizard and start researching the research_modules it chose. Any member may.

    Everything that could refuse the research is checked before anything is written, so a 409 leaves no persona
    behind: the persona cap, a research run already under way, the day's runs, and the accepted price. A retry with
    the same request id returns the persona it already made. Should the research still be refused after the
    persona is written (a race), the persona is kept and returned with no research run; its page offers one.
    """
    scope = project.scope
    pid = draft_persona_id(scope, body.request_id)
    # A retry of a submission that already succeeded: answer as the first one did, starting nothing again.
    if existing := await store.personas.get(scope, pid):
        job = await store.jobs.latest_for(scope, JobKind.research, pid)
        character = await store.jobs.latest_for(scope, JobKind.persona_character, pid)
        out = persona_out(existing, await store.research.latest_for(scope, pid), job, character)
        return await addressed(store, scope, SidKind.persona, out)
    # Everything that could refuse, before anything is written.
    if await store.personas.count(scope) >= settings.max_personas_per_project:
        raise HTTPException(
            409, f"This project already has {settings.max_personas_per_project} personas, the most it can hold."
        )
    if reason := await research_refusal(store, settings, scope, pid):
        raise HTTPException(409, reason)
    try:
        quote_id = body.quote_id
        if quote_id is None and mcp_connection.get() is not None:
            quote_id = (await offer(store, settings, scope, "research", pid)).id
        await check_reservation(store, scope, "research", pid, quote_id=quote_id)
    except BillingConflictError as e:
        raise HTTPException(409, str(e)) from e
    # Written only now that nothing above refused; the character and the research then start on it.
    seed = PersonaCreate.model_validate(body.model_dump(include=set(PersonaCreate.model_fields)))
    persona = await create_persona_record(
        seed, project, user.user_id, store, settings, persona_id=pid, research_modules=body.research_modules
    )
    character = await on_creation(store, settings, persona, user.user_id)
    try:
        job = await start_research(store, settings, persona, user.user_id, quote_id)
    except (ResearchRefusedError, BillingConflictError):
        # Lost a race after the checks: keep the persona, whose page offers the research again.
        job = None
    return await addressed(store, scope, SidKind.persona, persona_out(persona, job=job, character_job=character))


async def create_persona_record(
    body: PersonaCreate,
    project: Project,
    actor: str,
    store: Store,
    settings: Settings,
    *,
    persona_id: str | None = None,
    research_modules: list[ResearchModule] | None = None,
) -> Persona:
    """Persist the role before any optional, separately authorized background work."""
    try:
        return await add_persona(
            store, settings, project.scope, actor, body, persona_id=persona_id, research_modules=research_modules
        )
    except PersonaCapReachedError as e:
        raise HTTPException(
            409, f"This project already has {settings.max_personas_per_project} personas, the most it can hold."
        ) from e


@router.post("/{persona_id}/character", response_model=JobOut, status_code=201)
async def generate_character(
    persona_id: str,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobOut:
    """Generate a missing character for a legacy persona or retry a failed illustration."""
    persona = await store.personas.get(project.scope, persona_id)
    if persona is None:
        raise HTTPException(404, NOT_FOUND_PERSONA)
    try:
        return job_out(await request_character(store, settings, persona, user.user_id))
    except JobRefusedError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.patch("/{persona_id}/favorite", status_code=204)
async def set_persona_favorite(
    persona_id: str, body: PersonaFavorite, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> Response:
    """Save a persona's favorite status for everyone in its project."""
    updated = await store.personas.update(project.scope, persona_id, PersonaPatch(favorited=body.favorited))
    if updated is None:
        raise HTTPException(404, NOT_FOUND_PERSONA)
    await store.events.append(project.id, ["personas"])
    return Response(status_code=204)


@router.delete("/{persona_id}", status_code=204)
async def delete_persona(
    persona_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> Response:
    """Remove a persona. Scores it already gave stay in past runs. 404 if the project has no such persona."""
    if not await remove_persona(store, project.scope, persona_id):
        raise HTTPException(404, NOT_FOUND_PERSONA)
    return Response(status_code=204)
