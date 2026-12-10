# pyright: strict
"""Improve's API: a project's improvements of both kinds, its saved content formats, and the ready-made ones.

The module owns its router; `personascore.general.backend.api.app` only mounts it. Importing this module also
registers the AI writes task (writing.py), which is why the worker imports that module too.

You revise and AI writes share one record and one set of reads (docs/design/improve.md). They differ in how an
improvement starts and where its versions come from:

- a You revise improvement starts from a completed score with one scorecard. Its versions are the later completed
  scores of the same page with the same card revision and grading settings, found here on every read, so a score
  taken from Scoring counts as much as one taken from the improvement;
- an AI writes improvement is priced, then started with a job that writes its versions (writing.py).
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from functools import partial

from fastapi import APIRouter, Depends, HTTPException, Request

from personascore.general.backend.api.public_contract import once
from personascore.general.backend.api.schemas import job_out
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.formats import ContentFormat, ContentFormatDefinition
from personascore.general.backend.store.improvements import (
    Improvement,
    ImprovementDecision,
    PinnedScorecardRevision,
    Version,
)
from personascore.general.backend.store.jobs import Job
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import target
from personascore.general.backend.store.score_runs import ScoreRun
from personascore.general.backend.tenancy.agent_access import mcp_connection
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.references import addressed
from personascore.general.backend.tenancy.scope import load_project
from personascore.improvements.backend.schemas import (
    AiProgressOut,
    AiQuoteOut,
    AiQuoteRequest,
    ContentFormatCheckOut,
    ContentFormatOut,
    ContentFormatTemplateOut,
    HumanImprovementRequest,
    ImprovementCardOut,
    ImprovementDetailOut,
    ImprovementOut,
    Outcome,
    VersionOut,
)
from personascore.improvements.backend.scoring import beyond_noise, ranked
from personascore.improvements.backend.templates import TEMPLATES
from personascore.improvements.backend.writing import (
    SIZES,
    AiImprovementRequest,
    ImprovementRefusedError,
    job_of,
    price,
    start_ai_improvement,
)
from personascore.ontology.backend.enums import ImprovementMode, ImprovementSize, JobState, VersionOrigin
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.measures import grading_agreement
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sids import SidKind
from personascore.ontology.backend.stored import now
from personascore.scorecards.backend.improvement import is_revision, review_web_run

router = APIRouter(prefix="/api/projects/{project_id}", tags=["improvements"])

NOT_FOUND_FORMAT = "That format was not found."
NOT_FOUND_IMPROVEMENT = "That improvement was not found."
NO_STARTING_SCORE = "Choose a completed score made with one scorecard as the starting version."
NOT_A_VERSION = "Choose one of this improvement's versions: a later score of the same page, card and settings."
ALREADY_DECIDED = "A teammate has already recorded the decision."
MAX_SAVED = 50
"""The most formats one project keeps: a list to pick from, not an archive."""
TOO_MANY = f"A project keeps at most {MAX_SAVED} formats. Remove one you no longer use, then save again."


def format_out(saved: ContentFormat) -> ContentFormatOut:
    """A saved format as the API sends it."""
    return ContentFormatOut(
        id=saved.id, name=saved.name, description=saved.description, fields=saved.fields, updated_at=saved.updated_at
    )


@router.get(
    "/content-formats/templates", response_model=list[ContentFormatTemplateOut], dependencies=[Depends(load_project)]
)
async def list_templates() -> list[ContentFormatTemplateOut]:
    """The ready-made formats, in the order they are offered. The same for every project, but only for a member."""
    return [ContentFormatTemplateOut(**t.model_dump()) for t in TEMPLATES]


@router.post("/content-formats/check", response_model=ContentFormatCheckOut, dependencies=[Depends(load_project)])
async def check_format(body: ContentFormatDefinition) -> ContentFormatCheckOut:
    """A format as it would be kept, each field with the key its content goes under. 422 with the reason if it cannot be.

    The builder asks this before the founder types their own version, so that version is keyed the way the
    improvement will read it, and a format that could never be filled in is refused while they can still fix it.
    """
    return ContentFormatCheckOut(fields=body.fields)


@router.get("/content-formats", response_model=list[ContentFormatOut])
async def list_formats(
    project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> list[ContentFormatOut]:
    """The formats the project saved, newest first."""
    return [format_out(f) for f in await store.content_formats.list(project.scope, newest_first=True)]


@router.post("/content-formats", response_model=ContentFormatOut, status_code=201)
async def save_format(
    body: ContentFormatDefinition,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
) -> ContentFormatOut:
    """Save a format to use again. 409 when the project already keeps as many as it can."""
    scope = project.scope
    if await store.content_formats.count(scope) >= MAX_SAVED:
        raise HTTPException(409, TOO_MANY)
    tenant = {"workspace_id": scope.workspace_id, "project_id": scope.project_id}
    saved = ContentFormat(id=new_id("fmt"), **tenant, **body.model_dump(), created_by=user.user_id, updated_at=now())
    return format_out(await store.content_formats.insert(scope, saved))


@router.put("/content-formats/{format_id}", response_model=ContentFormatOut)
async def replace_format(
    format_id: str,
    body: ContentFormatDefinition,
    project: Project = Depends(load_project),
    store: Store = Depends(get_store),
) -> ContentFormatOut:
    """Save a format over itself. An improvement already started keeps the copy it was started with."""
    saved = await store.content_formats.replace(project.scope, format_id, body)
    if saved is None:
        raise HTTPException(404, NOT_FOUND_FORMAT)
    return format_out(saved)


@router.delete("/content-formats/{format_id}", status_code=204)
async def delete_format(format_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)) -> None:
    """Remove a saved format. Improvements that used it are untouched: each holds its own copy."""
    if not await store.content_formats.delete(project.scope, format_id):
        raise HTTPException(404, NOT_FOUND_FORMAT)


@router.post("/improvements/ai/quote", response_model=AiQuoteOut)
async def quote_ai_improvement(
    body: AiQuoteRequest,
    project: Project = Depends(load_project),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> AiQuoteOut:
    """The most an AI writes improvement with these scorecards and this size can cost. 409 for an unusable card."""
    scope = project.scope
    size = ImprovementSize(body.size)
    try:
        quote = await price(store, settings, scope, list(body.scorecard_revision_ids), size, has_starting=body.has_starting)
    except ImprovementRefusedError as e:
        raise HTTPException(409, str(e)) from e
    balance = await store.wallet.open(scope.workspace)
    plan = SIZES[size]
    return AiQuoteOut(
        id=quote.id,
        maximum_credits=quote.maximum,
        shortfall_credits=max(Decimal(0), quote.maximum - balance.balance),
        workspace_id=scope.workspace_id,
        gradings=quote.gradings,
        scorecards=len(quote.scorecard_revision_ids),
        versions=plan.rounds * plan.per_round,
        rounds=plan.rounds,
    )


# ---------------------------------------------------------------------------- You revise: versions are later scores


class _Scores:
    """A project's completed single-card scores, read once per request, to find each You revise version."""

    def __init__(self, runs: Iterable[ScoreRun], done: set[str]) -> None:
        self.by_id = {r.id: r for r in runs if len(r.cards) == 1 and r.cards[0].score is not None and r.job_id in done}

    @classmethod
    async def read(cls, store: Store, scope: ProjectScope) -> _Scores:
        done = {job.id for job in await store.jobs.list(scope) if job.state == JobState.done}
        return cls(await store.score_runs.list_card_runs(scope), done)

    def later(self, starting_version_id: str) -> list[ScoreRun]:
        """The completed scores comparable with the starting one and made after it, newest first."""
        start = self.by_id.get(starting_version_id)
        if start is None:
            return []
        key = review_web_run(start)
        found = [
            r
            for r in self.by_id.values()
            if is_revision(key, review_web_run(r), started=start.created_at, revised=r.created_at)
        ]
        return sorted(found, key=lambda r: r.created_at, reverse=True)


def _run_score(run: ScoreRun) -> float | None:
    return run.cards[0].score if run.cards else None


def _run_version(run: ScoreRun, origin: VersionOrigin) -> VersionOut:
    """A score of the page as a version: one check, with no range of its own."""
    score = _run_score(run)
    return VersionOut(
        id=run.id,
        origin=origin,
        label=run.comparison_label or run.url or "",
        score=score,
        low=score,
        high=score,
        checks=1,
        created_at=run.created_at,
        round=0,
        parent_ids=[],
        content=None,
        gradings=[],
    )


def _human_best(later: list[ScoreRun]) -> ScoreRun | None:
    """The best later score; the newest wins a tie, as it is the page as it stands."""
    scored = [r for r in later if _run_score(r) is not None]
    return max(scored, key=lambda r: _run_score(r) or 0, default=None)


# ---------------------------------------------------------------------------- both kinds


async def _out(
    store: Store,
    improvement: Improvement,
    *,
    scores: _Scores,
    job: Job | None,
    summaries: dict[str, Version],
) -> ImprovementOut:
    """An improvement as the list sends it, with its best and starting scores filled in for either kind."""
    ai = None
    # AI writes keeps its versions as written records; You revise reads them from the project's later scores.
    if improvement.ai is not None:
        plan = improvement.ai
        ai = AiProgressOut(
            format_name=plan.format.name,
            size=ImprovementSize(plan.size),
            rounds=plan.rounds,
            rounds_done=plan.rounds_done,
            final_check_completed=plan.final_check_completed,
            job=job_out(job) if job else None,
        )
        best = summaries.get(improvement.best_version_id or "")
        starting = summaries.get(improvement.starting_version_id or "")
        best_version_id, best_score = improvement.best_version_id, improvement.best_score
        starting_score = starting.score if starting else None
        # Agreement is only claimed for the leading version once its checks are complete.
        agreement = grading_agreement(best.check_scores) if best else None
        count = len([v for v in summaries.values() if v.improvement_id == improvement.id and v.round > 0])
    else:
        later = scores.later(improvement.starting_version_id or "")
        top = _human_best(later)
        start = scores.by_id.get(improvement.starting_version_id or "")
        best_version_id, best_score = (top.id, _run_score(top)) if top else (None, None)
        starting_score = _run_score(start) if start else None
        # A scored page carries its own range on its run; the list claims no agreement for it.
        agreement = None
        count = len(later)
    out = ImprovementOut(
        id=improvement.id,
        project_id=improvement.project_id,
        mode=improvement.mode,
        name=improvement.name,
        goal=improvement.goal,
        scorecards=[
            ImprovementCardOut(scorecard_revision_id=c.scorecard_revision_id, name=c.name) for c in improvement.cards
        ],
        starting_version_id=improvement.starting_version_id,
        starting_score=starting_score,
        best_version_id=best_version_id,
        best_score=best_score,
        best_agreement=agreement,
        version_count=count,
        decision=improvement.decision,
        created_at=improvement.created_at,
        ai=ai,
    )
    return await addressed(store, improvement.scope, SidKind.improvement, out)


def version_out(version: Version) -> VersionOut:
    """A written version as the API sends it."""
    return VersionOut(
        id=version.id,
        origin=version.origin,
        label=version.idea,
        score=version.score,
        low=version.low,
        high=version.high,
        agreement=grading_agreement(version.check_scores),
        checks=len(version.check_scores),
        created_at=version.created_at,
        round=version.round,
        parent_ids=version.parent_ids,
        content=version.content,
        gradings=version.gradings,
    )


def outcome_of(improvement: Improvement, versions: list[Version]) -> Outcome | None:
    """How an AI improvement's confirmed best stands against the founder's version; None with nothing to compare.

    "Better" is claimed only when the two versions' ranges do not overlap: a difference smaller than the spread
    between two gradings of the same content is not one the judges can tell apart (scoring.py).
    """
    by_id = {v.id: v for v in versions}
    best = by_id.get(improvement.best_version_id or "")
    own = by_id.get(improvement.starting_version_id or "")
    if not improvement.plan.final_check_completed or best is None or own is None or best.score is None or own.score is None:
        return None
    if best.id == own.id or best.score <= own.score:
        return "not_better"
    return "better" if beyond_noise(best, own) else "within_noise"


def _visible(improvement: Improvement, scores: _Scores, jobs: dict[str, Job]) -> bool:
    """Whether the list can say how an improvement stands: its starting score, or its job, can still be read."""
    if improvement.ai is not None:
        return improvement.ai.job_id is None or improvement.ai.job_id in jobs
    return (improvement.starting_version_id or "") in scores.by_id


@router.get("/improvements", response_model=list[ImprovementOut])
async def list_improvements(
    project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> list[ImprovementOut]:
    """The project's improvements of both kinds, newest first."""
    scope = project.scope
    found = await store.improvements.list(scope, newest_first=True)
    jobs = {job.id: job for job in await store.jobs.list(scope)}
    scores = await _Scores.read(store, scope)
    # Only each AI improvement's best and starting versions are read for the list, and how many were written.
    shown = [x for i in found if i.ai is not None for x in (i.best_version_id, i.starting_version_id) if x]
    summaries = {v.id: v for v in await store.improvement_versions.by_ids(scope, shown)}
    counts = await store.improvement_versions.written_counts(scope, [i.id for i in found if i.ai is not None])
    out: list[ImprovementOut] = []
    for improvement in found:
        # One whose starting score or job is gone cannot say how it stands, so it is left out rather than failing.
        if not _visible(improvement, scores, jobs):
            continue
        job = jobs.get(improvement.ai.job_id or "") if improvement.ai else None
        item = await _out(store, improvement, scores=scores, job=job, summaries=summaries)
        if improvement.ai is not None:
            item = item.model_copy(update={"version_count": counts.get(improvement.id, 0)})
        out.append(item)
    return out


@router.get("/improvements/{improvement_id}", response_model=ImprovementDetailOut)
async def get_improvement(
    improvement_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> ImprovementDetailOut:
    """One improvement with every version. 404 if the project has no such improvement."""
    scope = project.scope
    improvement = await store.improvements.get(scope, improvement_id)
    if improvement is None:
        raise HTTPException(404, NOT_FOUND_IMPROVEMENT)
    scores = await _Scores.read(store, scope)
    if improvement.ai is not None:
        # An AI improvement whose job record is gone cannot report its progress, so it is treated as missing.
        job = await job_of(store, improvement)
        if improvement.ai.job_id is not None and job is None:
            raise HTTPException(404, NOT_FOUND_IMPROVEMENT)
        versions = await store.improvement_versions.for_improvement(scope, improvement.id)
        # Judged versions come best first; those still waiting for a score follow in the order they were written.
        waiting = [v for v in versions if v.score is None]
        summary = await _out(store, improvement, scores=scores, job=job, summaries={v.id: v for v in versions})
        return ImprovementDetailOut(
            **summary.model_dump(),
            fields=improvement.ai.format.fields,
            versions=[version_out(v) for v in [*ranked(versions), *waiting]],
            outcome=outcome_of(improvement, versions),
        )
    # You revise: the starting score and every later comparable score of the same page are its versions.
    start = scores.by_id.get(improvement.starting_version_id or "")
    if start is None:
        raise HTTPException(404, NOT_FOUND_IMPROVEMENT)
    later = scores.later(start.id)
    summary = await _out(store, improvement, scores=scores, job=None, summaries={})
    ordered = sorted([start, *later], key=lambda r: -(_run_score(r) or 0))
    return ImprovementDetailOut(
        **summary.model_dump(),
        fields=[],
        versions=[_run_version(r, VersionOrigin.starting if r.id == start.id else VersionOrigin.revised) for r in ordered],
        # Whether a later score is beyond the judges' noise is read per criterion, beside the start (RevisionSheet).
        outcome=None,
    )


@router.post("/improvements", response_model=ImprovementOut, status_code=201)
async def start_human_improvement(
    body: HumanImprovementRequest,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
) -> ImprovementOut:
    """Start a You revise improvement from a completed score with one scorecard. 409 for any other score."""
    scope = project.scope
    scores = await _Scores.read(store, scope)
    start = scores.by_id.get(body.starting_version_id)
    if start is None:
        raise HTTPException(409, NO_STARTING_SCORE)
    card = start.cards[0]
    improvement = Improvement(
        id=new_id("imp"),
        workspace_id=scope.workspace_id,
        project_id=project.id,
        mode=ImprovementMode.human,
        name=body.name,
        goal=body.goal,
        cards=[PinnedScorecardRevision(scorecard_revision_id=card.scorecard_revision_id, name=card.name)],
        starting_version_id=start.id,
        created_by=user.user_id,
    )
    await store.improvements.insert(scope, improvement)
    await store.events.append(scope.project_id, ["improvements"])
    return await _out(store, improvement, scores=scores, job=None, summaries={})


@router.post("/improvements/ai", response_model=ImprovementOut, status_code=201)
async def post_ai_improvement(
    body: AiImprovementRequest,
    request: Request,
    *,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> ImprovementOut:
    """Start an AI writes improvement, claiming a receipt before an agent request can reserve credits."""
    start = partial(_start_ai, store, settings, project, user.user_id, body)
    if connection := mcp_connection.get():
        return await once(store, connection, request, body.request_id, ImprovementOut, start=start)
    return await start()


async def _start_ai(
    store: Store, settings: Settings, project: Project, uid: str, body: AiImprovementRequest
) -> ImprovementOut:
    """Translate domain refusals at the app boundary for browser and MCP callers."""
    try:
        improvement, job = await start_ai_improvement(store, settings, project, uid, body)
    except ImprovementRefusedError as e:
        raise HTTPException(409, str(e)) from e
    versions = await store.improvement_versions.for_improvement(project.scope, improvement.id)
    return await _out(store, improvement, scores=_Scores([], set()), job=job, summaries={v.id: v for v in versions})


@router.post("/improvements/{improvement_id}/decision", response_model=ImprovementOut)
async def decide_improvement(
    improvement_id: str,
    body: ImprovementDecision,
    project: Project = Depends(load_project),
    store: Store = Depends(get_store),
) -> ImprovementOut:
    """Record which version the team chose and why.

    409 for a version that is not this improvement's, or for a second decision.
    """
    scope = project.scope
    improvement = await store.improvements.get(scope, improvement_id)
    if improvement is None:
        raise HTTPException(404, NOT_FOUND_IMPROVEMENT)
    scores = await _Scores.read(store, scope)
    if improvement.ai is not None:
        versions = await store.improvement_versions.for_improvement(scope, improvement.id)
        allowed = {v.id for v in versions if v.score is not None}
    else:
        allowed = {r.id for r in scores.later(improvement.starting_version_id or "")}
        # A You revise version is a score run, which an agent may name by its reference (`run:...`).
        run = await target(store, scope, SidKind.run, body.version_id)
        body = body.model_copy(update={"version_id": run or body.version_id})
    if body.version_id not in allowed:
        raise HTTPException(409, NOT_A_VERSION)
    # The decision is written only where none is, so two teammates deciding at once cannot overwrite each other.
    if not await store.improvements.decide(scope, improvement.id, body):
        raise HTTPException(409, ALREADY_DECIDED)
    await store.events.append(scope.project_id, ["improvements"])
    # The answer is the improvement as the list shows it, now with its decision.
    decided = improvement.model_copy(update={"decision": body})
    job = await job_of(store, improvement)
    versions = await store.improvement_versions.for_improvement(scope, improvement.id) if improvement.ai else []
    return await _out(store, decided, scores=scores, job=job, summaries={v.id: v for v in versions})
