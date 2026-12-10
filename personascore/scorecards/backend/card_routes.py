# pyright: strict
"""The scorecard library's API: list, create, read, revise and archive standalone cards.

A card is a scorecard_id of immutable revisions (store/scorecards.py); a link to a revision always opens that revision,
and `current_id` leads to the newest. Each revision keeps its questions and optional authoring source.
"""

from fastapi import APIRouter, Depends, HTTPException

from personascore.general.backend.api.schemas import JobOut, job_out
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.committee_members import PersonaRoster, committee_refs
from personascore.general.backend.store.committees import Committee
from personascore.general.backend.store.jobs import Job
from personascore.general.backend.store.personas import Persona
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import reference, target
from personascore.general.backend.store.scorecard_avatars import ScorecardAvatar
from personascore.general.backend.store.scorecards import (
    CardContent,
    ScorecardAuthoringSource,
    ScorecardRevision,
    SharedPersonaVersion,
)
from personascore.general.backend.store.suggestions import ScorecardDraft
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.scope import load_project
from personascore.general.backend.work.jobs import JobRefusedError
from personascore.ontology.backend.enums import CardOrigin, CardTemplate, JobKind, JobState
from personascore.ontology.backend.persona_reference import PersonaReference, SharedPersonaRef
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sids import SidKind, parse_sid
from personascore.scorecards.backend.avatars import on_creation, request_avatar
from personascore.scorecards.backend.drafts import DraftRequest, resolve_authoring_inputs, start_draft
from personascore.scorecards.backend.schemas import (
    ArchiveChange,
    CardCreate,
    CardDetail,
    CardEdit,
    CardListing,
    DraftOut,
    LastScoreOut,
    SourcePersonaOut,
    TemplateOut,
)
from personascore.scorecards.backend.templates import NAMES, VISITS, template_calibration, template_criteria

router = APIRouter(prefix="/api/projects/{project_id}/scorecards")
NOT_FOUND = "This scorecard could not be found."
STALE = "Someone saved a newer version. Compare it with your draft before editing again."


async def _card(store: Store, scope: ProjectScope, card_id: str) -> ScorecardRevision:
    card = await store.scorecards.get(scope, card_id)
    if card is None:
        raise HTTPException(404, NOT_FOUND)
    return card


async def _require_card_id(store: Store, scope: ProjectScope, value: str, expected: str) -> None:
    """Assert the requested scorecard owns the pinned revision inside this project."""
    parsed = parse_sid(value, SidKind.scorecard)
    if value == expected:
        return
    if parsed and parsed[1] is None and await store.sids.resolve(scope, SidKind.scorecard, parsed[0]) == expected:
        return
    raise HTTPException(404, NOT_FOUND)


class _Roster:
    """Resolve the visible authoring sources for each card."""

    def __init__(self, personas: PersonaRoster, committees: list[Committee]) -> None:
        self.personas = personas
        self.committees = {c.id: c for c in committees}

    @classmethod
    async def read(
        cls, store: Store, scope: ProjectScope, cards: list[ScorecardRevision], committees: list[Committee]
    ) -> "_Roster":
        refs = committee_refs(committees) + [ref for card in cards for ref in card.authoring_source.persona_refs]
        refs.extend(SharedPersonaRef(kind="shared", listing_id=v.listing_id) for card in cards for v in card.shared_versions)
        return cls(await PersonaRoster.read(store, scope, refs), committees)

    def committee(self, card: ScorecardRevision) -> Committee | None:
        """The saved committee the card names, if it names one that still exists."""
        return self.committees.get(card.authoring_source.committee_id or "")

    def source_personas(self, card: ScorecardRevision) -> list[SourcePersonaOut]:
        """Resolve local sources live and keep the recorded shared input for saved cards."""
        committee = self.committee(card)
        refs = committee_refs([committee]) if committee is not None else card.authoring_source.persona_refs
        pinned = {v.listing_id: v for v in card.shared_versions}
        # A changed committee cannot rewrite which shared profiles informed this revision.
        refs = [ref for ref in refs if not isinstance(ref, SharedPersonaRef) or not pinned or ref.listing_id in pinned]
        refs = list(dict.fromkeys([*refs, *(SharedPersonaRef(kind="shared", listing_id=key) for key in pinned)]))
        return [out for ref in refs if (out := self._source_persona(ref, pinned)) is not None]

    def _source_persona(self, ref: PersonaReference, pinned: dict[str, SharedPersonaVersion]) -> SourcePersonaOut | None:
        """An old version keeps its title; the live directory only supplies artwork for a matching version."""
        persona = self.personas.resolve(ref)
        if isinstance(ref, SharedPersonaRef):
            pin = pinned.get(ref.listing_id)
            profile = self.personas.shared.get(ref.listing_id)
            return SourcePersonaOut(
                persona_ref=ref,
                name=pin.name if pin else (profile.name if profile else "Unavailable shared persona"),
                color=None,
                character=profile.character
                if profile and (pin is None or pin.snapshot_version == profile.snapshot_version)
                else None,
            )
        if isinstance(persona, Persona):
            return SourcePersonaOut(
                persona_id=persona.id,
                persona_ref=ref,
                name=persona.name,
                color=persona.persona_color,
                character=persona.character,
            )
        return None


def _listing(
    card: ScorecardRevision, roster: _Roster, avatar: ScorecardAvatar | None, drawing: Job | None, url_segment: str
) -> CardListing:
    """The card as the library lists it. `drawing` is the newest avatar job on its scorecard_id, if there has been one."""
    committee = roster.committee(card)
    return CardListing(
        scorecard_id=card.scorecard_id,
        scorecard_revision_id=card.id,
        current_revision_id=card.id,
        revision_number=card.revision_number,
        url_segment=url_segment,
        name=card.name,
        description=card.description,
        authoring_source=card.authoring_source,
        source_personas=roster.source_personas(card),
        shared_versions=card.shared_versions,
        committee_name=committee.name if committee else None,
        origin=card.origin,
        template=card.template,
        criteria_count=len(card.criteria),
        archived=card.archived,
        created_at=card.created_at,
        avatar=avatar.image if avatar else None,
        # Once the picture exists its job is history; before that, the job says whether to wait or ask again.
        avatar_job=job_out(drawing) if drawing and not avatar else None,
    )


async def _detail(store: Store, scope: ProjectScope, card: ScorecardRevision) -> CardDetail:
    current = await store.scorecards.current(scope, card.scorecard_id)
    if current is not None:
        card = card.model_copy(update={"archived": current.archived})
    roster = await _Roster.read(store, scope, [card], await store.committees.list(scope))
    source_personas = roster.source_personas(card)
    # The avatar is the scorecard_id's, so an old revision's link shows the same picture as the current one.
    avatar = await store.scorecard_avatars.for_scorecard(scope, card.scorecard_id)
    drawing = await store.jobs.latest_for(scope, JobKind.scorecard_avatar, card.scorecard_id)
    segment = await reference(store, scope, SidKind.scorecard, card.id, segment=True)
    return CardDetail(
        **_listing(card, roster, avatar, drawing, segment).model_dump(exclude={"current_revision_id", "last_score"}),
        last_score=(await _latest_scores(store, scope, card.scorecard_id)).get(card.scorecard_id),
        current_revision_id=current.id if current else card.id,
        persona_name=source_personas[0].name if source_personas else None,
        character=source_personas[0].character if source_personas else None,
        criteria=card.criteria,
    )


async def _source_here(store: Store, scope: ProjectScope, source: ScorecardAuthoringSource) -> list[SharedPersonaVersion]:
    """Use the same validation as the worker for new or changed source selections."""
    try:
        return (await resolve_authoring_inputs(store, scope, source)).shared_versions
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


def _content(base: CardContent, **changes: object) -> CardContent:
    """`base` with `changes`, validated as a whole: a card's rules apply to the combination, not each field."""
    try:
        return CardContent.model_validate({**base.model_dump(), **changes})
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.get("")
async def list_cards(
    persona: str | None = None,
    project: Project = Depends(load_project),
    store: Store = Depends(get_store),
    *,
    archived: bool = False,
) -> list[CardListing]:
    """The library: each unarchived card at its current revision. With `persona`, cards informed by that persona."""
    scope = project.scope
    committees = await store.committees.list(scope)
    if persona:
        sits_on = [c.id for c in committees if any(m.persona_id == persona for m in c.members)]
        cards = await store.scorecards.for_persona(scope, persona, sits_on)
    else:
        cards = await store.scorecards.list_current(scope, archived=archived)
    roster = await _Roster.read(store, scope, cards, committees)
    latest = await _latest_scores(store, scope)
    # Two reads for the whole library's avatars and the jobs drawing them, whatever the number of cards.
    avatars = await store.scorecard_avatars.by_scorecard(scope)
    drawing = await store.jobs.latest_by_subject(scope, JobKind.scorecard_avatar)
    return [
        _listing(
            card,
            roster,
            avatars.get(card.scorecard_id),
            drawing.get(card.scorecard_id),
            await reference(store, scope, SidKind.scorecard, card.scorecard_id, segment=True),
        ).model_copy(update={"last_score": latest.get(card.scorecard_id)})
        for card in cards
    ]


async def _latest_scores(store: Store, scope: ProjectScope, scorecard_id: str | None = None) -> dict[str, LastScoreOut]:
    """Index the newest usable independent result under each card's scorecard_id."""
    latest = await store.score_runs.latest_card_results(scope, scorecard_id)
    agreements = await store.scorecard_evaluations.agreements(
        scope, [card.evaluation_id for _, _, card, _ in latest.values() if card.evaluation_id]
    )
    return {
        scorecard_id: LastScoreOut(
            run_id=run_id,
            score=card.score,
            low=card.low,
            high=card.high,
            scored_at=at,
            source_label=source,
            revision_number=card.version,
            agreement=agreements.get(card.evaluation_id or ""),
        )
        for scorecard_id, (run_id, at, card, source) in latest.items()
        if card.score is not None
    }


@router.get("/templates")
async def list_templates(project: Project = Depends(load_project)) -> list[TemplateOut]:
    """The fixed templates a card can start from, with their questions ready to edit."""
    del project  # Loaded only so membership is checked, as on every project route.
    return [TemplateOut(template=t, name=NAMES[t], visit=VISITS[t], criteria=template_criteria(t)) for t in CardTemplate]


async def _finished_draft(
    store: Store, scope: ProjectScope, draft_id: str, user_id: str, *, base_scorecard_revision_id: str | None = None
) -> ScorecardDraft:
    """Return only a finished, calibrated draft owned by this author and meant for this base revision."""
    draft = await store.scorecard_drafts.get(scope, draft_id)
    job = await store.jobs.get(scope, draft.job_id) if draft else None
    if (
        job is None
        or job.kind != JobKind.scorecard_draft
        or job.state != JobState.done
        or draft is None
        or draft.created_by != user_id
        or draft.base_scorecard_revision_id != base_scorecard_revision_id
        or draft.calibration is None
        or not draft.criteria
    ):
        raise HTTPException(404, "This calibrated draft could not be found.")
    return draft


@router.post("", status_code=201)
async def create_card(
    body: CardCreate,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> CardDetail:
    """Publish a calibrated or template scorecard and queue its avatar once per request."""
    scope = project.scope
    # A retry returns the already-published revision even if a source has since been withdrawn.
    scorecard_id = store.scorecards.request_scorecard_id(scope, body.request_id)
    existing = await store.scorecards.get(scope, store.scorecards.revision_id_for(scope, scorecard_id, 1))
    if existing:
        return await _detail(store, scope, await store.scorecards.insert_once(scope, existing))
    # The server owns both the calibrated rubric and its authoring provenance.
    if body.origin == CardOrigin.template and body.template is not None and body.draft_id is None:
        criteria = template_criteria(body.template)
        calibration = template_calibration()
        shared_versions = await _source_here(store, scope, body.authoring_source)
    elif body.origin == CardOrigin.described and body.draft_id is not None and body.template is None:
        draft = await _finished_draft(store, scope, body.draft_id, user.user_id)
        # Calibration only applies to the exact wizard inputs that produced it.
        if (draft.request_id, draft.name, draft.description, draft.authoring_source) != (
            body.request_id,
            body.name,
            body.description,
            body.authoring_source,
        ):
            raise HTTPException(422, "Generate a new draft after changing the scorecard's inputs.")
        criteria, calibration = draft.criteria, draft.calibration
        shared_versions = draft.shared_versions or await _source_here(store, scope, body.authoring_source)
    else:
        raise HTTPException(422, "Choose a template or generate a calibrated draft.")
    # A completed shared proposal retains the versions it used, independent of later directory changes.
    content = CardContent(
        name=body.name,
        description=body.description or None,
        authoring_source=body.authoring_source,
        shared_versions=shared_versions,
        template=body.template,
        criteria=criteria,
        calibration=calibration,
    )
    card = await store.scorecards.create(scope, body.request_id, content, CardOrigin(body.origin))
    await store.events.append(project.id, ["scorecards"])
    # After the card is stored, and never able to fail the request: the card is usable without its picture.
    await on_creation(store, settings, card, user.user_id)
    return await _detail(store, scope, card)


@router.post("/drafts", status_code=201)
async def post_draft(
    body: DraftRequest,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobOut:
    """Ask the model to propose a described card's questions. 409 while one is at work on this draft, or at the cap."""
    await _source_here(store, project.scope, body.authoring_source)
    if body.base_scorecard_revision_id is not None:
        base = await _card(store, project.scope, body.base_scorecard_revision_id)
        latest = await store.scorecards.current(project.scope, base.scorecard_id)
        if latest is None or latest.id != base.id:
            raise HTTPException(409, STALE)
    try:
        return job_out(await start_draft(store, settings, project, user.user_id, body))
    except JobRefusedError as e:
        raise HTTPException(409, str(e)) from e


@router.get("/drafts/by-job/{job_id}")
async def read_draft_for_job(
    job_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> DraftOut:
    """A proposal's progress and, once it is done, its questions. 404 if the project has no such proposal."""
    job = await store.jobs.get(project.scope, job_id)
    if job is None or job.kind != JobKind.scorecard_draft:
        raise HTTPException(404, "This proposal could not be found.")
    draft = await store.scorecard_drafts.for_job(project.scope, job_id) if job.state == JobState.done else None
    return DraftOut(job=job_out(job), draft_id=draft.id if draft else None, criteria=draft.criteria if draft else None)


@router.get("/drafts/{draft_id}")
async def read_draft(draft_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)) -> DraftOut:
    """Read a completed draft by its own identity."""
    draft = await store.scorecard_drafts.get(project.scope, draft_id)
    job = await store.jobs.get(project.scope, draft.job_id) if draft else None
    if draft is None or job is None or job.kind != JobKind.scorecard_draft or job.state != JobState.done:
        raise HTTPException(404, "This proposal could not be found.")
    return DraftOut(job=job_out(job), draft_id=draft.id, criteria=draft.criteria)


@router.get("/{scorecard_id}")
async def read_card(
    scorecard_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> CardDetail:
    """Read the current scorecard or the revision pinned by a browser link."""
    scope = project.scope
    pin = await target(store, scope, SidKind.scorecard, scorecard_id)
    if pin is None:
        raise HTTPException(404, NOT_FOUND)
    return await _detail(store, scope, await _card(store, scope, pin))


@router.get("/{scorecard_id}/revisions/{scorecard_revision_id}")
async def read_revision(
    scorecard_id: str,
    scorecard_revision_id: str,
    project: Project = Depends(load_project),
    store: Store = Depends(get_store),
) -> CardDetail:
    """Read one precisely identified revision of the named scorecard."""
    scope = project.scope
    card = await _card(store, scope, scorecard_revision_id)
    await _require_card_id(store, scope, scorecard_id, card.scorecard_id)
    return await _detail(store, scope, card)


@router.post("/{card_id}/avatar", status_code=201)
async def draw_avatar(
    card_id: str,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> JobOut:
    """Draw the avatar of a card that has none: one made before avatars existed, or whose last attempt failed.

    Any revision's id names the card. 409 if it has an avatar, one is being drawn, or the workspace has started
    the day's avatars.
    """
    card = await _card(store, project.scope, card_id)
    try:
        return job_out(await request_avatar(store, settings, card, user.user_id))
    except JobRefusedError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/{scorecard_id}/revisions", status_code=201)
async def publish_revision(
    scorecard_id: str,
    body: CardEdit,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
) -> CardDetail:
    """Publish an immutable revision from the caller's pinned base."""
    scope = project.scope
    base = await _card(store, scope, body.base_scorecard_revision_id)
    await _require_card_id(store, scope, scorecard_id, base.scorecard_id)
    changes: dict[str, object]
    if body.draft_id is not None and body.name is None:
        draft = await _finished_draft(store, scope, body.draft_id, user.user_id, base_scorecard_revision_id=base.id)
        if draft.authoring_source is None or draft.name is None:
            raise HTTPException(422, "Generate a fresh draft before publishing.")
        # Take every calibration input from the saved job, including the authoring source.
        changes = {
            "name": draft.name,
            "description": draft.description,
            "authoring_source": draft.authoring_source,
            "shared_versions": draft.shared_versions or await _source_here(store, scope, draft.authoring_source),
            "template": None,
            "criteria": draft.criteria,
            "calibration": draft.calibration,
        }
    elif body.name is not None and body.draft_id is None:
        changes = {"name": body.name}
    else:
        raise HTTPException(422, "Rename the scorecard or supply a calibrated draft.")
    # The pinned base makes concurrent publication and rename race for the same revision.
    revised = await store.scorecards.revise(scope, base, _content(base.content(), **changes))
    if revised is None:
        raise HTTPException(409, STALE)
    await store.events.append(project.id, ["scorecards"])
    return await _detail(store, scope, revised)


@router.post("/{scorecard_id}/archive")
async def archive_card(
    scorecard_id: str, body: ArchiveChange, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> CardDetail:
    """Change the stable scorecard's availability without publishing a revision."""
    scope = project.scope
    parsed = parse_sid(scorecard_id, SidKind.scorecard)
    if parsed is not None and parsed[1] is None:
        scorecard_id = await store.sids.resolve(scope, SidKind.scorecard, parsed[0]) or scorecard_id
    card = await store.scorecards.current(scope, scorecard_id)
    if card is None:
        raise HTTPException(404, NOT_FOUND)
    # Only the library entry changes. Past runs keep their exact pinned revisions.
    if card.archived != body.archived:
        if await store.scorecards.set_archived(scope, scorecard_id, body.archived) is None:
            raise HTTPException(404, NOT_FOUND)
        await store.events.append(project.id, ["scorecards"])
    return await _detail(store, scope, card)
