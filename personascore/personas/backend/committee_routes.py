# pyright: strict
"""The committees API: a project's saved committees of personas, and saving, editing and removing one.

Committees are defined where personas are (docs/design/information-architecture.md, "Buying committees") and are
chosen as a scorecard's source. Every route takes its project through `load_project`, which has already checked the
caller's membership.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response

from personascore.general.backend.store import Store
from personascore.general.backend.store.committee_members import PersonaRoster, committee_refs
from personascore.general.backend.store.committees import Committee
from personascore.general.backend.store.personas import Persona
from personascore.general.backend.store.projects import Project
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.references import addressed
from personascore.general.backend.tenancy.scope import load_project
from personascore.ontology.backend.sids import SidKind
from personascore.personas.backend.committees import (
    MAX_COMMITTEES,
    CommitteeCapReachedError,
    CommitteeRefusedError,
    add_committee,
    edit_committee,
    remove_committee,
)
from personascore.personas.backend.schemas import CommitteeCreate, CommitteeEdit, CommitteeMemberOut, CommitteeOut

router = APIRouter(prefix="/api/projects/{project_id}/committees", tags=["personas"])

NOT_FOUND = "That committee was not found."


def committee_out(committee: Committee, roster: PersonaRoster) -> CommitteeOut:
    """Keep withdrawn shared seats visible so editors can replace them explicitly."""
    members: list[CommitteeMemberOut] = []
    for member in committee.members:
        persona = roster.resolve(member.ref)
        if persona is None and member.ref.kind == "project":
            continue
        members.append(
            CommitteeMemberOut(
                persona_ref=member.ref,
                persona_id=member.persona_id,
                name=persona.name if persona else "Unavailable shared persona",
                persona_color=persona.persona_color if isinstance(persona, Persona) else None,
                character=persona.character if persona else None,
                buying_role=persona.buying_role if persona else None,
                available=persona is not None,
                authoring_weight=member.authoring_weight,
            )
        )
    return CommitteeOut(
        id=committee.id,
        project_id=committee.project_id,
        name=committee.name,
        description=committee.description,
        members=members,
        created_at=committee.created_at,
    )


async def _out(store: Store, committee: Committee) -> CommitteeOut:
    roster = await PersonaRoster.read(store, committee.scope, committee_refs([committee]))
    return await addressed(store, committee.scope, SidKind.committee, committee_out(committee, roster))


@router.get("")
async def list_committees(project: Project = Depends(load_project), store: Store = Depends(get_store)) -> list[CommitteeOut]:
    """The project's committees, oldest first."""
    committees = await store.committees.list(project.scope)
    roster = await PersonaRoster.read(store, project.scope, committee_refs(committees))
    return [await addressed(store, project.scope, SidKind.committee, committee_out(c, roster)) for c in committees]


@router.post("", status_code=201)
async def post_committee(
    body: CommitteeCreate,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
) -> CommitteeOut:
    """Save a committee. 422 for a persona not in the project; 409 at the project's committee cap."""
    try:
        committee = await add_committee(store, project.scope, user.user_id, body)
    except CommitteeRefusedError as e:
        raise HTTPException(422, str(e)) from e
    except CommitteeCapReachedError as e:
        raise HTTPException(409, f"A project can hold {MAX_COMMITTEES} committees. Remove one first.") from e
    return await _out(store, committee)


@router.get("/{committee_id}")
async def get_committee(
    committee_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> CommitteeOut:
    """One committee. 404 if the project has no such committee."""
    committee = await store.committees.get(project.scope, committee_id)
    if committee is None:
        raise HTTPException(404, NOT_FOUND)
    return await _out(store, committee)


@router.patch("/{committee_id}")
async def patch_committee(
    committee_id: str, body: CommitteeEdit, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> CommitteeOut:
    """Rename a committee, or change who sits on it and with what authoring weights."""
    try:
        committee = await edit_committee(store, project.scope, committee_id, body)
    except CommitteeRefusedError as e:
        raise HTTPException(422, str(e)) from e
    if committee is None:
        raise HTTPException(404, NOT_FOUND)
    return await _out(store, committee)


@router.delete("/{committee_id}", status_code=204)
async def delete_committee(
    committee_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> Response:
    """Remove a committee. 404 if the project has no such committee."""
    if not await remove_committee(store, project.scope, committee_id):
        raise HTTPException(404, NOT_FOUND)
    return Response(status_code=204)
