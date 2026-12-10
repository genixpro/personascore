# pyright: strict
"""Portable authoring operations for authenticated project members."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from personascore.general.backend.api.schemas import JobOut, job_out
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.personas import Persona
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.research import PersonaResearchReport
from personascore.general.backend.store.scorecards import CardContent, ScorecardRevision
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.scope import load_project
from personascore.general.backend.terminal_installation import InstalledProject
from personascore.ontology.backend.ids import PersonaId, ResearchId, ScorecardRevisionId
from personascore.ontology.backend.sids import SidKind, parse_sid
from personascore.personas.backend.personas import PersonaCapReachedError, add_persona
from personascore.personas.backend.schemas import PersonaCreate

router = APIRouter(prefix="/api/projects/{project_id}/cli", tags=["Terminal authoring"])


class PortablePersona(Persona):
    """Portable persona with the same id field used by CLI list and show commands."""

    id: PersonaId = Field(description="Project persona identifier.")


class PortableResearch(PersonaResearchReport):
    """Saved research with a terminal-facing identifier."""

    id: ResearchId = Field(description="Project research identifier.")


class PortableScorecard(ScorecardRevision):
    """Immutable scorecard revision with its terminal-facing identifier."""

    id: ScorecardRevisionId = Field(description="Project scorecard revision identifier.")


@router.post("/personas", status_code=201, response_model=PortablePersona)
async def import_persona(
    body: PersonaCreate,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> Persona:
    """Add a portable definition without starting research."""
    try:
        return await add_persona(store, settings, project.scope, user.user_id, body)
    except PersonaCapReachedError as error:
        raise HTTPException(409, "The project has reached its persona limit.") from error


@router.get("/research", response_model=list[PortableResearch])
async def research(
    project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> list[PersonaResearchReport]:
    """List research belonging to the selected project."""
    return await store.research.list(project.scope)


@router.get("/research/{research_id}", response_model=PortableResearch)
async def research_record(
    research_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> PersonaResearchReport:
    """Read one saved research record."""
    record = await store.research.get(project.scope, research_id)
    if record is None:
        raise HTTPException(404, "Research not found.")
    return record


def installed(
    project: Project = Depends(load_project), user: User = Depends(current_user), store: Store = Depends(get_store)
) -> InstalledProject:
    """Use the same portable scorecard validation for direct and remote project access."""
    return InstalledProject(store, user, project)


@router.post("/scorecards", status_code=201, response_model=PortableScorecard)
async def import_scorecard(
    body: CardContent, reuse: bool = False, member: InstalledProject = Depends(installed)
) -> ScorecardRevision:
    """Create a scorecard_id, or reuse an identical pinned file for job submission."""
    try:
        return await member.publish_card(body, reuse_import=reuse)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.put("/scorecards/{scorecard_id}/revisions/{scorecard_revision_id}", response_model=PortableScorecard)
async def revise_scorecard(
    scorecard_id: str,
    scorecard_revision_id: str,
    body: CardContent,
    member: InstalledProject = Depends(installed),
) -> ScorecardRevision:
    """Publish portable content as a new revision of a current project card."""
    scope = member.project.scope
    before = await member.scorecards.get(scope, scorecard_revision_id)
    address = parse_sid(scorecard_id, SidKind.scorecard)
    if address and address[1] is None:
        scorecard_id = await member.store.sids.resolve(scope, SidKind.scorecard, address[0]) or scorecard_id
    if before is None or before.scorecard_id != scorecard_id:
        raise HTTPException(404, "Scorecard not found.")
    try:
        content = await member.validate_card(body)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    # Publish only against the revision the editor actually read.
    result = await member.scorecards.revise(scope, before, content)
    if result is None:
        raise HTTPException(409, "Specify the current revision.")
    await member.store.events.append(scope.project_id, ["scorecards"])
    return result


@router.get("/jobs/{job_id}")
async def job_status(job_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)) -> JobOut:
    """Resume observing a job after leaving the terminal."""
    job = await store.jobs.get(project.scope, job_id)
    if not job:
        raise HTTPException(404, "Job not found.")
    return job_out(job)
