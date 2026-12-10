# pyright: strict
"""The optimizer's API: a project's saved formats, the ready-made ones, and its optimizations.

The module owns its router; `personascore.general.backend.api.app` only mounts it. Importing this module also
registers the optimization task (runs.py), which is why the worker imports that module too.
"""

from __future__ import annotations

from decimal import Decimal
from functools import partial

from fastapi import APIRouter, Depends, HTTPException, Request

from personascore.general.backend.api.public_contract import once
from personascore.general.backend.api.schemas import job_out
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.formats import ContentFormat, ContentFormatDefinition
from personascore.general.backend.store.jobs import Job
from personascore.general.backend.store.optimizations import Candidate, ContentOptimization
from personascore.general.backend.store.projects import Project
from personascore.general.backend.tenancy.agent_access import mcp_connection
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.scope import load_project
from personascore.ontology.backend.enums import OptimizationSize
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.measures import Agreement, grading_agreement
from personascore.ontology.backend.stored import now
from personascore.optimizer.backend.runs import (
    SIZES,
    ContentOptimizationRequest,
    OptimizationRefusedError,
    price,
    start_optimization,
)
from personascore.optimizer.backend.schemas import (
    ContentFormatCheckOut,
    ContentFormatOut,
    ContentFormatTemplateOut,
    ContentOptimizationDetailOut,
    ContentOptimizationOut,
    ContentOptimizationQuoteOut,
    ContentOptimizationQuoteRequest,
    ContentOptimizationScorecardOut,
    OptimizationCandidateOut,
    Outcome,
)
from personascore.optimizer.backend.scoring import beyond_noise, ranked
from personascore.optimizer.backend.templates import TEMPLATES

router = APIRouter(prefix="/api/projects/{project_id}", tags=["optimizer"])

NOT_FOUND_FORMAT = "That format was not found."
NOT_FOUND_OPTIMIZATION = "That optimization was not found."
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
    optimization will read it, and a format that could never be filled in is refused while they can still fix it.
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
    """Save a format over itself. An optimization already started keeps the copy it was started with."""
    saved = await store.content_formats.replace(project.scope, format_id, body)
    if saved is None:
        raise HTTPException(404, NOT_FOUND_FORMAT)
    return format_out(saved)


@router.delete("/content-formats/{format_id}", status_code=204)
async def delete_format(format_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)) -> None:
    """Remove a saved format. Optimizations that used it are untouched: each holds its own copy."""
    if not await store.content_formats.delete(project.scope, format_id):
        raise HTTPException(404, NOT_FOUND_FORMAT)


@router.post("/content-optimizations/quote", response_model=ContentOptimizationQuoteOut)
async def quote_optimization(
    body: ContentOptimizationQuoteRequest,
    project: Project = Depends(load_project),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> ContentOptimizationQuoteOut:
    """The most an optimization with these scorecards and this size can cost. 409 when a scorecard cannot be used."""
    scope = project.scope
    size = OptimizationSize(body.size)
    try:
        quote = await price(store, settings, scope, list(body.scorecard_revision_ids), size, has_starting=body.has_starting)
    except OptimizationRefusedError as e:
        raise HTTPException(409, str(e)) from e
    balance = await store.wallet.open(scope.workspace)
    plan = SIZES[size]
    candidates = plan.rounds * plan.per_round
    return ContentOptimizationQuoteOut(
        id=quote.id,
        maximum_credits=quote.maximum,
        shortfall_credits=max(Decimal(0), quote.maximum - balance.balance),
        workspace_id=scope.workspace_id,
        gradings=quote.gradings,
        scorecards=len(quote.scorecard_revision_ids),
        candidates=candidates,
        rounds=plan.rounds,
    )


def optimization_out(
    optimization: ContentOptimization, job: Job, best_agreement: Agreement | None = None
) -> ContentOptimizationOut:
    """A stored optimization and its job as the list sends them."""
    return ContentOptimizationOut(
        id=optimization.id,
        project_id=optimization.project_id,
        name=optimization.name,
        goal=optimization.goal,
        format_name=optimization.format.name,
        size=OptimizationSize(optimization.size),
        rounds=optimization.rounds,
        rounds_done=optimization.rounds_done,
        final_check_completed=optimization.final_check_completed,
        scorecards=[
            ContentOptimizationScorecardOut(scorecard_revision_id=c.scorecard_revision_id, name=c.name)
            for c in optimization.cards
        ],
        best_candidate_id=optimization.best_candidate_id,
        best_agreement=best_agreement,
        best_score=optimization.best_score,
        baseline_candidate_id=optimization.baseline_candidate_id,
        created_at=optimization.created_at,
        job=job_out(job),
    )


def candidate_out(candidate: Candidate) -> OptimizationCandidateOut:
    """A stored candidate as the API sends it."""
    return OptimizationCandidateOut(
        id=candidate.id,
        round=candidate.round,
        origin=candidate.origin,
        parent_ids=candidate.parent_ids,
        idea=candidate.idea,
        content=candidate.content,
        score=candidate.score,
        low=candidate.low,
        high=candidate.high,
        agreement=grading_agreement(candidate.check_scores),
        checks=len(candidate.check_scores),
        gradings=candidate.gradings,
    )


def outcome_of(optimization: ContentOptimization, candidates: list[Candidate]) -> Outcome | None:
    """How the confirmed best stands against the founder's version; None when there is nothing to compare yet.

    "Better" is claimed only when the two candidates' ranges do not overlap: a difference smaller than the spread
    between two gradings of the same content is not one the judges can tell apart (scoring.py).
    """
    by_id = {c.id: c for c in candidates}
    best = by_id.get(optimization.best_candidate_id or "")
    own = by_id.get(optimization.baseline_candidate_id or "")
    if not optimization.final_check_completed or best is None or own is None or best.score is None or own.score is None:
        return None
    if best.id == own.id or best.score <= own.score:
        return "not_better"
    return "better" if beyond_noise(best, own) else "within_noise"


@router.get("/content-optimizations", response_model=list[ContentOptimizationOut])
async def list_optimizations(
    project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> list[ContentOptimizationOut]:
    """The project's optimizations, newest first."""
    scope = project.scope
    jobs = {job.id: job for job in await store.jobs.list(scope)}
    found = await store.content_optimizations.list(scope, newest_first=True)
    # One whose job is missing cannot say how it stands, so it is left out rather than failing the list.
    agreements = await store.candidates.agreements(scope, [o.best_candidate_id for o in found if o.best_candidate_id])
    return [
        optimization_out(o, job, agreements.get(o.best_candidate_id or ""))
        for o in found
        if (job := jobs.get(o.job_id)) is not None
    ]


@router.post("/content-optimizations", response_model=ContentOptimizationOut, status_code=201)
async def post_optimization(
    body: ContentOptimizationRequest,
    request: Request,
    *,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> ContentOptimizationOut:
    """Start an optimization, claiming a receipt before an agent request can reserve credits."""
    start = partial(_start, store, settings, project, user.user_id, body)
    if connection := mcp_connection.get():
        return await once(store, connection, request, body.request_id, ContentOptimizationOut, start=start)
    return await start()


async def _start(
    store: Store, settings: Settings, project: Project, user_id: str, body: ContentOptimizationRequest
) -> ContentOptimizationOut:
    """Translate domain refusals at the app boundary for browser and MCP callers."""
    try:
        optimization, job = await start_optimization(store, settings, project, user_id, body)
    except OptimizationRefusedError as e:
        raise HTTPException(409, str(e)) from e
    return optimization_out(optimization, job)


@router.get("/content-optimizations/{optimization_id}", response_model=ContentOptimizationDetailOut)
async def get_optimization(
    optimization_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> ContentOptimizationDetailOut:
    """One optimization with its format and candidates. 404 if the project has no such optimization."""
    scope = project.scope
    optimization = await store.content_optimizations.get(scope, optimization_id)
    job = await store.jobs.get(scope, optimization.job_id) if optimization else None
    if optimization is None or job is None:
        raise HTTPException(404, NOT_FOUND_OPTIMIZATION)
    candidates = await store.candidates.for_optimization(scope, optimization_id)
    waiting = [c for c in candidates if c.score is None]
    best = next((c for c in candidates if c.id == optimization.best_candidate_id), None)
    agreement = grading_agreement(best.check_scores) if best else None
    return ContentOptimizationDetailOut(
        **optimization_out(optimization, job, agreement).model_dump(),
        fields=optimization.format.fields,
        candidates=[candidate_out(c) for c in [*ranked(candidates), *waiting]],
        outcome=outcome_of(optimization, candidates),
    )
