# pyright: strict
"""Authenticated directory, opt-in publication, review, and copying a frozen profile into a project."""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, StringConstraints

from personascore.general.backend.api.schemas import Out
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.directory import Publication, SharedProfile, is_link_key
from personascore.general.backend.store.personas import Persona
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.research import PersonaResearch
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.scope import ProjectAccess, load_project, load_project_access
from personascore.ontology.backend.character import PersonaCharacter
from personascore.ontology.backend.enums import BuyingRole, MemberRole
from personascore.ontology.backend.evidence import backing_of
from personascore.personas.backend.characters import on_creation
from personascore.personas.backend.routes import persona_out
from personascore.personas.backend.schemas import ClaimOut, PersonaOut, ResearchOut, SourceOut

router = APIRouter(prefix="/api", tags=["persona directory"], dependencies=[Depends(current_user)])
DIR = "/persona-directory"
PROJECT = "/projects/{project_id}/personas"
SHARE = PROJECT + "/{persona_id}/sharing"
type Origin = Literal["editorial", "community"]
type Decision = Literal["approve", "decline", "withdraw"]


class DirectoryEntry(Out):
    """Public listing metadata and version for a preview or import."""

    id: str = Field(description="Address of this listing or link.")
    version: str = Field(description="Exact snapshot shown.")
    publisher: str = Field(description="Publisher display name.")
    origin: Origin = Field(description="Editorial or community.")
    character: PersonaCharacter | None = Field(default=None, description="Generated fictional identity, once ready.")
    name: str = Field(description="Persona title.")
    segment: str = Field(description="Audience segment.")
    buying_role: BuyingRole = Field(description="Role in a purchase.")
    description: str = Field(description="Publisher-confirmed description.")
    researched_at: datetime | None = Field(description="Date of original research.")


class DirectoryDetail(DirectoryEntry):
    """Public evidence in the same shape used by project findings."""

    research: ResearchOut | None = Field(description="Shareable research, if available.")


class DirectoryPage(Out):
    """The approved directory and review capability for this account."""

    entries: list[DirectoryEntry] = Field(description="Discoverable listings.")
    reviewer: bool = Field(description="Whether the user can moderate submissions.")


class SharingState(Out):
    """The source team's private view of publication status."""

    preview: DirectoryDetail = Field(description="Current shareable fields.")
    link: str | None = Field(description="Active unlisted link.")
    listing: str | None = Field(description="Approved listing id.")
    pending: DirectoryDetail | None = Field(
        description="Frozen submission awaiting review, visible only to the source team."
    )
    reason: str = Field(description="Reviewer feedback.")


class ShareRequest(BaseModel):
    """Confirmation of the publisher and the exact preview the user saw."""

    publisher: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] = Field(
        description="Publisher display name."
    )
    version: str = Field(description="Preview version confirmed.")


class ReviewItem(DirectoryDetail):
    """One actionable version in the reviewer's queue."""

    status: Literal["pending", "published"] = Field(description="Which channel is under review.")


class ReviewRequest(BaseModel):
    """Review a specific version. A decline has a reason for the submitter."""

    decision: Decision = Field(description="Review action.")
    version: str = Field(description="Version reviewed.")
    reason: str = Field(default="", max_length=1000, description="Feedback for the submitting team.")


def snapshot(persona: Persona, packet: PersonaResearch | None) -> SharedProfile:
    """Build an allowlisted snapshot from project data, before either publication channel can see it."""
    claims = packet.findings if packet else []
    role_ids = packet.role_source_ids if packet else []
    referenced = set(role_ids).union(*(c.source_ids for c in claims))
    demographics = packet.demographics if packet else None
    referenced.update({sid for item in demographics or () for sid in item.citations()})
    profile = SharedProfile(
        name=persona.name,
        character=persona.character,
        segment=persona.segment,
        buying_role=persona.buying_role,
        description=persona.description,
        publisher="",
        origin="community",
        version="",
        researched_at=packet.created_at if packet else None,
        model=packet.model if packet else "",
        role_confidence=packet.role_confidence if packet and role_ids else None,
        role_summary=packet.role_summary if packet and role_ids else "",
        role_source_ids=role_ids,
        claims=claims,
        demographics=demographics,
        sources=[s.model_copy(update={"excerpts": []}) for s in packet.sources if s.id in referenced] if packet else [],
        # What the research covered when there is research; otherwise what the persona asks to be researched.
        sections=packet.sections if packet else persona.sections,
    )
    return profile.versioned()


def entry(key: str, p: SharedProfile) -> DirectoryEntry:
    """Project only public metadata."""
    return DirectoryEntry(id=key, **p.model_dump())


def detail(key: str, p: SharedProfile) -> DirectoryDetail:
    """Reconstruct a display packet without any source tenant identifiers."""
    sources = {s.id: s for s in p.sources}
    packet = (
        ResearchOut(
            id=f"res_{p.version}",
            created_at=p.researched_at,
            model=p.model,
            role_summary=p.role_summary,
            role_confidence=p.role_confidence,
            role_source_ids=p.role_source_ids,
            sections=p.sections,
            demographics=p.demographics,
            claims=[ClaimOut(**c.model_dump(), backing=backing_of(sources[i] for i in c.source_ids)) for c in p.claims],
            sources=[SourceOut.model_validate(s.model_dump(), from_attributes=True) for s in p.sources],
            searches=[],
        )
        if p.researched_at
        else None
    )
    return DirectoryDetail(**entry(key, p).model_dump(), research=packet)


async def current(project: Project, persona_id: str, store: Store) -> SharedProfile:
    """Membership is established before looking up a source persona or packet."""
    persona = await store.personas.get(project.scope, persona_id)
    if persona is None:
        raise HTTPException(404, "Persona not found.")
    return snapshot(persona, await store.research.latest_for(project.scope, persona_id))


def state(profile: SharedProfile, record: Publication | None) -> SharingState:
    """The link and feedback stay within the source project."""
    return SharingState(
        preview=detail("", profile),
        link=record.token if record else None,
        listing=record.id if record and record.published else None,
        pending=detail(record.id, record.pending) if record and record.pending else None,
        reason=record.reason if record else "",
    )


@router.get(SHARE)
async def sharing(
    persona_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> SharingState:
    """Preview exactly the fields that can leave this project."""
    return state(await current(project, persona_id, store), await store.directory.own(project.scope, persona_id))


@router.post(SHARE + "/{action}")
async def share(
    action: Literal["link", "submit"],
    persona_id: str,
    body: ShareRequest,
    *,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
) -> SharingState:
    """Freeze the confirmed version separately for a capability link or a review."""
    preview = await current(project, persona_id, store)
    if body.version != preview.version:
        raise HTTPException(409, "This persona changed. Reload its preview.")
    profile = preview.model_copy(update={"publisher": body.publisher}).versioned()
    if action == "submit":
        if not profile.claims:
            raise HTTPException(409, "Research needs at least one cited finding before submission.")
        record = await store.directory.submit(project.scope, persona_id, profile)
    else:
        record = await store.directory.create_link(project.scope, persona_id, profile, user.uid)
    return state(preview, record)


@router.delete(SHARE + "/link", status_code=204)
async def revoke(
    persona_id: str,
    access: ProjectAccess = Depends(load_project_access),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
) -> Response:
    """Revoke only this team's link, leaving reviewed publication untouched."""
    if not await store.directory.revoke(
        access.scope, persona_id, user.uid, owner=access.membership.role == MemberRole.owner
    ):
        raise HTTPException(404, "No revocable link found.")
    return Response(status_code=204)


@router.get(DIR)
async def browse(
    user: User = Depends(current_user), settings: Settings = Depends(get_settings), store: Store = Depends(get_store)
) -> DirectoryPage:
    """Only approved versions are discoverable."""
    return DirectoryPage(
        entries=[entry(r.id, r.published) for r in await store.directory.listings() if r.published],
        reviewer=user.uid in settings.directory_reviewer_uids,
    )


def require_reviewer(user: User = Depends(current_user), settings: Settings = Depends(get_settings)) -> None:
    """Platform review authority is separate from organization membership."""
    if user.uid not in settings.directory_reviewer_uids:
        raise HTTPException(403, "Directory reviewer access required.")


@router.get(DIR + "/review", dependencies=[Depends(require_reviewer)])
async def queue(store: Store = Depends(get_store)) -> list[ReviewItem]:
    """Show the exact version for every available moderation action."""
    items: list[ReviewItem] = []
    for record in await store.directory.listings(review=True):
        if record.pending:
            items.append(ReviewItem(**detail(record.id, record.pending).model_dump(), status="pending"))
        if record.published:
            items.append(ReviewItem(**detail(record.id, record.published).model_dump(), status="published"))
    return items


@router.post(DIR + "/review/{key}", status_code=204, dependencies=[Depends(require_reviewer)])
async def decide(key: str, body: ReviewRequest, store: Store = Depends(get_store)) -> Response:
    """Only approve an evidenced version or return a reason for decline."""
    if body.decision == "decline" and not body.reason.strip():
        raise HTTPException(422, "Give a reason for declining this submission.")
    if not await store.directory.decide(key, body.version, body.decision, body.reason.strip()):
        raise HTTPException(409, "This version has changed. Reload the review queue.")
    return Response(status_code=204)


async def resolve(key: str, store: Store) -> SharedProfile:
    """Expired capabilities and missing listings look identical."""
    profile = await store.directory.visible(key)
    if profile is None:
        raise HTTPException(404, "This shared persona is unavailable.")
    return profile


@router.get(DIR + "/{key}")
async def read(key: str, response: Response, store: Store = Depends(get_store)) -> DirectoryDetail:
    """Read one approved or unlisted snapshot."""
    response.headers["Cache-Control"] = "private, no-store"
    return detail(key, await resolve(key, store))


@router.post(PROJECT + "/import/{key}", status_code=201)
async def copy_persona(
    key: str,
    version: str,
    request_id: UUID,
    *,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> PersonaOut:
    """Materialize evidence first so a visible imported persona is always complete, even across a retry."""
    p = await resolve(key, store)
    if p.version != version:
        raise HTTPException(409, "This listing changed. Reload its preview.")
    scope = project.scope
    suffix = sha256(f"{scope.org_id}/{project.id}/{key}/{version}/{request_id}".encode()).hexdigest()
    pid = f"per_{suffix}"
    # Count first: a concurrent retry may just have filled the last slot with this same persona.
    if await store.personas.count(scope) >= settings.max_personas_per_project and not await store.personas.get(scope, pid):
        raise HTTPException(409, "This project is at its persona limit.")
    packet = None
    if p.researched_at:
        packet = await store.research.insert_once(
            scope,
            PersonaResearch(
                id=f"res_{suffix}",
                org_id=scope.org_id,
                project_id=project.id,
                created_at=p.researched_at,
                persona_id=pid,
                catalog_version=p.version,
                model=p.model,
                role_summary=p.role_summary,
                role_confidence=p.role_confidence,
                role_source_ids=p.role_source_ids,
                claims=p.claims,
                sources=p.sources,
                sections=p.sections,
                demographics=p.demographics,
                created_by=user.uid,
            ),
        )
    person = await store.personas.insert_once(
        scope,
        Persona(
            id=pid,
            org_id=scope.org_id,
            project_id=project.id,
            name=p.name,
            character=p.character,
            description=p.description,
            segment=p.segment,
            buying_role=p.buying_role,
            catalog_version=p.version,
            # Only an approved listing's id is kept: it lets the Personas screen mark that listing "In project".
            # An unlisted link's key is a revocable capability and must not spread to every project member.
            listing_id=None if is_link_key(key) else key,
            sections=p.sections,
            created_by=user.uid,
        ),
    )
    await store.events.append(project.id, ["personas"])
    return persona_out(person, packet, character_job=await on_creation(store, settings, person, user.uid))
