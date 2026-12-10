# pyright: strict
"""The scorecard library's API: list, create, read, revise and archive standalone cards.

A card is a lineage of immutable revisions (store/scorecards.py); a link to a revision always opens that revision,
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
from personascore.general.backend.store.scorecard_avatars import ScorecardAvatar
from personascore.general.backend.store.scorecards import CardContent, Scorecard, ScorecardSource, SharedPersonaVersion
from personascore.general.backend.store.suggestions import ScorecardDraft
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.references import addressed
from personascore.general.backend.tenancy.scope import load_project
from personascore.general.backend.work.jobs import JobRefusedError
from personascore.ontology.backend.enums import CardOrigin, CardTemplate, JobKind, JobState
from personascore.ontology.backend.persona_reference import PersonaReference, SharedPersonaRef
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sids import SidKind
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


async def _card(store: Store, scope: ProjectScope, card_id: str) -> Scorecard:
    card = await store.scorecards.get(scope, card_id)
    if card is None:
        raise HTTPException(404, NOT_FOUND)
    return card


class _Roster:
    """Resolve the visible authoring sources for each card."""

    def __init__(self, personas: PersonaRoster, committees: list[Committee]) -> None:
        self.personas = personas
        self.committees = {c.id: c for c in committees}

    @classmethod
    async def read(cls, store: Store, scope: ProjectScope, cards: list[Scorecard], committees: list[Committee]) -> "_Roster":
        refs = committee_refs(committees) + [ref for card in cards for ref in card.source.persona_refs]
        refs.extend(SharedPersonaRef(kind="shared", listing_id=v.listing_id) for card in cards for v in card.shared_versions)
        return cls(await PersonaRoster.read(store, scope, refs), committees)

    def committee(self, card: Scorecard) -> Committee | None:
        """The saved committee the card names, if it names one that still exists."""
        return self.committees.get(card.source.committee_id or "")

    def source_personas(self, card: Scorecard) -> list[SourcePersonaOut]:
        """Resolve local sources live and keep the recorded shared input for saved cards."""
        committee = self.committee(card)
        refs = committee_refs([committee]) if committee is not None else card.source.persona_refs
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
                character=profile.character if profile and (pin is None or pin.version == profile.version) else None,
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


def _listing(card: Scorecard, roster: _Roster, avatar: ScorecardAvatar | None, drawing: Job | None) -> CardListing:
    """The card as the library lists it. `drawing` is the newest avatar job on its lineage, if there has been one."""
    committee = roster.committee(card)
    return CardListing(
        id=card.id,
        lineage=card.lineage,
        name=card.name,
        description=card.description,
        source=card.source,
        source_personas=roster.source_personas(card),
        shared_versions=card.shared_versions,
        committee_name=committee.name if committee else None,
        origin=card.origin,
        template=card.template,
        version=card.version,
        criteria_count=len(card.criteria),
        archived=card.archived,
        created_at=card.created_at,
        avatar=avatar.image if avatar else None,
        # Once the picture exists its job is history; before that, the job says whether to wait or ask again.
        avatar_job=job_out(drawing) if drawing and not avatar else None,
    )


async def _detail(store: Store, scope: ProjectScope, card: Scorecard) -> CardDetail:
    current = await store.scorecards.current(scope, card.lineage)
    roster = await _Roster.read(store, scope, [card], await store.committees.list(scope))
    source_personas = roster.source_personas(card)
    # The avatar is the lineage's, so an old revision's link shows the same picture as the current one.
    avatar = await store.scorecard_avatars.for_lineage(scope, card.lineage)
    drawing = await store.jobs.latest_for(scope, JobKind.scorecard_avatar, card.lineage)
    out = CardDetail(
        **_listing(card, roster, avatar, drawing).model_dump(exclude={"last_score"}),
        last_score=(await _latest_scores(store, scope, card.lineage)).get(card.lineage),
        current_id=current.id if current else card.id,
        persona_name=source_personas[0].name if source_personas else None,
        character=source_personas[0].character if source_personas else None,
        criteria=card.criteria,
    )
    return await addressed(store, scope, SidKind.scorecard, out)


async def _source_here(store: Store, scope: ProjectScope, source: ScorecardSource) -> list[SharedPersonaVersion]:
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
    avatars = await store.scorecard_avatars.by_lineage(scope)
    drawing = await store.jobs.latest_by_subject(scope, JobKind.scorecard_avatar)
    return [
        await addressed(
            store,
            scope,
            SidKind.scorecard,
            _listing(card, roster, avatars.get(card.lineage), drawing.get(card.lineage)).model_copy(
                update={"last_score": latest.get(card.lineage)}
            ),
            latest=True,
        )
        for card in cards
    ]


async def _latest_scores(store: Store, scope: ProjectScope, lineage: str | None = None) -> dict[str, LastScoreOut]:
    """Index the newest usable independent result under each card's lineage."""
    latest = await store.score_runs.latest_card_results(scope, lineage)
    agreements = await store.evaluations.agreements(
        scope, [card.evaluation_id for _, _, card, _ in latest.values() if card.evaluation_id]
    )
    return {
        lineage: LastScoreOut(
            run_id=run_id,
            score=card.score,
            low=card.low,
            high=card.high,
            scored_at=at,
            source_label=source,
            version=card.version,
            agreement=agreements.get(card.evaluation_id or ""),
        )
        for lineage, (run_id, at, card, source) in latest.items()
        if card.score is not None
    }


@router.get("/templates")
async def list_templates(project: Project = Depends(load_project)) -> list[TemplateOut]:
    """The fixed templates a card can start from, with their questions ready to edit."""
    del project  # Loaded only so membership is checked, as on every project route.
    return [TemplateOut(template=t, name=NAMES[t], visit=VISITS[t], criteria=template_criteria(t)) for t in CardTemplate]


async def _finished_draft(
    store: Store, scope: ProjectScope, job_id: str, uid: str, *, base_id: str | None = None
) -> ScorecardDraft:
    """Return only a finished, calibrated draft owned by this author and meant for this base revision."""
    job = await store.jobs.get(scope, job_id)
    draft = await store.scorecard_drafts.for_job(scope, job_id)
    if (
        job is None
        or job.kind != JobKind.scorecard_draft
        or job.state != JobState.done
        or draft is None
        or draft.created_by != uid
        or draft.base_id != base_id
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
    lineage = store.scorecards.request_lineage(scope, body.request_id)
    existing = await store.scorecards.get(scope, store.scorecards.version_id(scope, lineage, 1))
    if existing:
        return await _detail(store, scope, existing)
    # The server owns both the calibrated rubric and its authoring provenance.
    if body.origin == CardOrigin.template and body.template is not None and body.draft_job_id is None:
        criteria = template_criteria(body.template)
        calibration = template_calibration()
        shared_versions = await _source_here(store, scope, body.source)
    elif body.origin == CardOrigin.described and body.draft_job_id is not None and body.template is None:
        draft = await _finished_draft(store, scope, body.draft_job_id, user.uid)
        # Calibration only applies to the exact wizard inputs that produced it.
        if (draft.request_id, draft.name, draft.description, draft.source) != (
            body.request_id,
            body.name,
            body.description,
            body.source,
        ):
            raise HTTPException(422, "Generate a new draft after changing the scorecard's inputs.")
        criteria, calibration = draft.criteria, draft.calibration
        shared_versions = draft.shared_versions or await _source_here(store, scope, body.source)
    else:
        raise HTTPException(422, "Choose a template or generate a calibrated draft.")
    # A completed shared proposal retains the versions it used, independent of later directory changes.
    content = CardContent(
        name=body.name,
        description=body.description or None,
        source=body.source,
        shared_versions=shared_versions,
        template=body.template,
        criteria=criteria,
        calibration=calibration,
    )
    card = await store.scorecards.create(scope, body.request_id, content, CardOrigin(body.origin))
    await store.events.append(project.id, ["scorecards"])
    # After the card is stored, and never able to fail the request: the card is usable without its picture.
    await on_creation(store, settings, card, user.uid)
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
    await _source_here(store, project.scope, body.source)
    if body.base_id is not None:
        base = await _card(store, project.scope, body.base_id)
        latest = await store.scorecards.current(project.scope, base.lineage)
        if latest is None or latest.id != base.id:
            raise HTTPException(409, STALE)
    try:
        return job_out(await start_draft(store, settings, project, user.uid, body))
    except JobRefusedError as e:
        raise HTTPException(409, str(e)) from e


@router.get("/drafts/{job_id}")
async def read_draft(job_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)) -> DraftOut:
    """A proposal's progress and, once it is done, its questions. 404 if the project has no such proposal."""
    job = await store.jobs.get(project.scope, job_id)
    if job is None or job.kind != JobKind.scorecard_draft:
        raise HTTPException(404, "This proposal could not be found.")
    draft = await store.scorecard_drafts.for_job(project.scope, job_id)
    return DraftOut(job=job_out(job), criteria=draft.criteria if draft and job.state == JobState.done else None)


@router.get("/{card_id}")
async def read_card(card_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)) -> CardDetail:
    """Read the specific revision pinned by this link, including after later edits."""
    return await _detail(store, project.scope, await _card(store, project.scope, card_id))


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
        return job_out(await request_avatar(store, settings, card, user.uid))
    except JobRefusedError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/{card_id}/versions", status_code=201)
async def edit_card(
    card_id: str,
    body: CardEdit,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
) -> CardDetail:
    """Rename or publish a calibrated draft based on the current revision."""
    scope = project.scope
    base = await _card(store, scope, card_id)
    changes: dict[str, object]
    if body.draft_job_id is not None and body.name is None:
        draft = await _finished_draft(store, scope, body.draft_job_id, user.uid, base_id=base.id)
        if draft.source is None or draft.name is None:
            raise HTTPException(422, "Generate a fresh draft before publishing.")
        # Take every calibration input from the saved job, including the authoring source.
        changes = {
            "name": draft.name,
            "description": draft.description,
            "source": draft.source,
            "shared_versions": draft.shared_versions or await _source_here(store, scope, draft.source),
            "template": None,
            "criteria": draft.criteria,
            "calibration": draft.calibration,
        }
    elif body.name is not None and body.draft_job_id is None:
        changes = {"name": body.name}
    else:
        raise HTTPException(422, "Rename the scorecard or supply a calibrated draft.")
    # The pinned base makes concurrent publication and rename race for the same revision.
    revised = await store.scorecards.revise(scope, base, _content(base.content(), **changes))
    if revised is None:
        raise HTTPException(409, STALE)
    await store.events.append(project.id, ["scorecards"])
    return await _detail(store, scope, revised)


@router.post("/{card_id}/archive", status_code=201)
async def archive_card(
    card_id: str, body: ArchiveChange, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> CardDetail:
    """Archive a card, hiding it from the library and from scoring, or restore it. Either is a new revision."""
    scope = project.scope
    base = await _card(store, scope, card_id)
    if base.archived == body.archived:
        return await _detail(store, scope, base)
    revised = await store.scorecards.revise(scope, base, _content(base.content(), archived=body.archived))
    if revised is None:
        raise HTTPException(409, STALE)
    await store.events.append(project.id, ["scorecards"])
    return await _detail(store, scope, revised)
