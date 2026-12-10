# pyright: strict
"""Saving and changing committees: the rules the committee routes apply, kept apart from HTTP so they can be tested.

A committee is a named group of a project's personas, each with an authoring weight (store/committees.py). These rules
keep every saved committee inside its project: each member must be one of the project's personas. A committee
change also changes what a card judged by it shows, so it is announced to both the personas and scorecards topics.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from personascore.general.backend.store import Store
from personascore.general.backend.store.committee_members import PersonaRoster
from personascore.general.backend.store.committees import Committee, CommitteeMember, CommitteePatch
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import ProjectScope
from personascore.personas.backend.schemas import CommitteeCreate, CommitteeEdit

# Enough for every buying situation a small team scores against; it bounds what the scoring choice lists.
MAX_COMMITTEES = 20
TOPICS = ["personas", "scorecards"]


class CommitteeRefusedError(Exception):
    """The committee cannot be saved as asked. The message says why, in words for the user."""


class CommitteeCapReachedError(Exception):
    """The project already holds as many committees as it may."""


async def _members_here(store: Store, scope: ProjectScope, members: list[CommitteeMember]) -> list[CommitteeMember]:
    """Refuse a member who is not one of the project's personas, so a committee cannot point outside its project."""
    roster = await PersonaRoster.read(store, scope, (m.ref for m in members))
    for member in members:
        if roster.resolve(member.ref) is None:
            if member.ref.kind == "shared":
                raise CommitteeRefusedError("A chosen shared persona is unavailable. Remove or replace it.")
            raise CommitteeRefusedError("A chosen persona is not in this project.")
    return members


async def add_committee(store: Store, scope: ProjectScope, user_id: str, body: CommitteeCreate) -> Committee:
    """Save a new committee. Raises CommitteeCapReachedError at the cap, CommitteeRefusedError for a stranger.

    As with personas, the count and the insert are two steps; one over the cap in a race is harmless.
    """
    if await store.committees.count(scope) >= MAX_COMMITTEES:
        raise CommitteeCapReachedError
    try:
        committee = Committee(
            id=new_id("com"),
            workspace_id=scope.workspace_id,
            project_id=scope.project_id,
            name=body.name,
            description=body.description,
            members=await _members_here(store, scope, body.members),
            created_by=user_id,
        )
    except ValueError as e:
        raise CommitteeRefusedError(str(e)) from e
    committee = await store.committees.insert(scope, committee)
    await store.events.append(scope.project_id, TOPICS)
    return committee


async def edit_committee(store: Store, scope: ProjectScope, committee_id: str, body: CommitteeEdit) -> Committee | None:
    """Apply the fields the edit gives; None if the project has no such committee. Raises CommitteeRefusedError."""
    current = await store.committees.get(scope, committee_id)
    if current is None:
        return None

    # Resolve people through this project's hosted roster before building the typed patch.
    async def check_members(members: list[CommitteeMember]) -> None:
        await _members_here(store, scope, members)

    try:
        patch = await committee_patch(body, validate_members=check_members)
        if not patch.model_fields_set:
            return current
        edited = await store.committees.update(scope, committee_id, patch)
    except ValueError as e:
        raise CommitteeRefusedError(str(e)) from e
    # Publish only after the repository accepts and validates the merged record.
    if edited is not None:
        await store.events.append(scope.project_id, TOPICS)
    return edited


async def committee_patch(
    body: CommitteeEdit, *, validate_members: Callable[[list[CommitteeMember]], Awaitable[None]]
) -> CommitteePatch:
    """Prepare a typed edit, keeping every field the operator omitted."""
    if body.members is not None:
        await validate_members(body.members)
    return CommitteePatch.model_validate(body.model_dump(exclude_none=True))


async def remove_committee(store: Store, scope: ProjectScope, committee_id: str) -> bool:
    """Delete a committee. Cards it judged keep naming it and say it is gone; their past results are unchanged."""
    removed = await store.committees.delete(scope, committee_id)
    if removed:
        await store.events.append(scope.project_id, TOPICS)
    return removed
