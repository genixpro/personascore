# pyright: strict
"""The scoring API: starting a scoring run, listing a project's runs, and one run with its results.

The module owns its router; `personascore.general.backend.api.app` only mounts it. Importing this module also
registers the scoring task (runs.py), which is why the worker imports it too.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from personascore.general.backend.api.schemas import job_out
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import FileStore, Store, get_files
from personascore.general.backend.store.evaluations import ScorecardEvaluation
from personascore.general.backend.store.jobs import Job
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import reference
from personascore.general.backend.store.score_runs import ScoreRun, WebSource
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.general.backend.tenancy.references import addressed
from personascore.general.backend.tenancy.scope import load_project
from personascore.ontology.backend.enums import Viewport
from personascore.ontology.backend.ids import ScorecardId
from personascore.ontology.backend.measures import Agreement, grading_agreement
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.scoring_input import DocumentScoringInput, WebScoringInput
from personascore.ontology.backend.sids import SidKind
from personascore.scorecards.backend.card_routes import router as cards_router
from personascore.scorecards.backend.loop_routes import router as loops_router
from personascore.scorecards.backend.runs import RunRefusedError, start_run
from personascore.scorecards.backend.schemas import (
    CriterionResultOut,
    RunCardOut,
    ScorecardEvaluationOut,
    ScorecardRunCreate,
    ScoreRunDetailOut,
    ScoreRunOut,
)
from personascore.sites.backend.schemas import scoring_evidence_out

router = APIRouter(tags=["scorecards"])
router.include_router(cards_router)
router.include_router(loops_router)
_RUNS = "/api/projects/{project_id}/score-runs"

NOT_FOUND_RUN = "That scoring run was not found."
NOT_FOUND_CARD = "That scorecard was not found."


def evaluation_out(evaluation: ScorecardEvaluation) -> ScorecardEvaluationOut:
    """A stored evaluation as the API sends it."""
    return ScorecardEvaluationOut(
        id=evaluation.id,
        scorecard_revision_id=evaluation.scorecard_revision_id,
        model=evaluation.model,
        score=evaluation.score,
        low=evaluation.low,
        high=evaluation.high,
        agreement=grading_agreement(evaluation.sample_scores),
        sample_scores=evaluation.sample_scores,
        repeats=len(evaluation.sample_scores),
        criterion_results=[CriterionResultOut(**c.model_dump()) for c in evaluation.criterion_results],
        error=evaluation.error,
    )


async def run_out(
    store: Store, scope: ProjectScope, run: ScoreRun, job: Job, agreements: dict[str, Agreement | None] | None = None
) -> ScoreRunOut:
    """A stored run and its job as the list sends them."""
    if agreements is None:
        agreements = await store.scorecard_evaluations.agreements(
            scope, [c.evaluation_id for c in run.cards if c.evaluation_id]
        )
    out = ScoreRunOut(
        id=run.id,
        project_id=run.project_id,
        scoring_input=run.document or WebSource(kind="web", url=run.url or "", viewport=run.viewport or Viewport.desktop),
        has_cover=run.has_cover,
        judge_id=run.judge_id or run.tier,
        judge=run.effective_judge,
        judge_name=run.judge_name,
        passing_score=run.passing_score,
        scorecard_revision_ids=run.scorecard_revision_ids,
        evaluation_summaries=[
            RunCardOut(
                scorecard_revision_id=card.scorecard_revision_id,
                scorecard_id=card.scorecard_id,
                name=card.name,
                revision_number=card.version,
                evaluation_id=card.evaluation_id,
                score=card.score,
                low=card.low,
                high=card.high,
                error=card.error,
                agreement=agreements.get(card.evaluation_id or ""),
                url_segment=await reference(store, scope, SidKind.scorecard, card.scorecard_revision_id, segment=True),
            )
            for card in run.cards
        ],
        created_at=run.created_at,
        job=job_out(job),
    )
    return await addressed(store, scope, SidKind.run, out)


@router.get(_RUNS, response_model=list[ScoreRunOut])
async def list_runs(
    project: Project = Depends(load_project),
    store: Store = Depends(get_store),
    scorecard_id: Annotated[
        ScorecardId | None,
        Query(description="Filter by stable scorecard ID across every revision. 404 if the scorecard does not exist."),
    ] = None,
) -> list[ScoreRunOut]:
    """The project's scoring runs, newest first. Filter by scorecard to follow its history across revisions."""
    scope = project.scope
    if scorecard_id is None:
        runs = await store.score_runs.list_card_runs(scope)
    else:
        if await store.scorecards.entries.get(scope, scorecard_id) is None:
            raise HTTPException(404, NOT_FOUND_CARD)
        revision_ids = await store.scorecards.revision_ids(scope, scorecard_id)
        runs = await store.score_runs.for_scorecards(scope, revision_ids)
    jobs = await store.jobs.for_ids(scope, [run.job_id for run in runs])
    # A run whose job is missing cannot say how it stands, so it is left out rather than failing the list.
    agreements = await store.scorecard_evaluations.agreements(
        scope, [c.evaluation_id for run in runs for c in run.cards if c.evaluation_id]
    )
    return [await run_out(store, scope, run, job, agreements) for run in runs if (job := jobs.get(run.job_id)) is not None]


@router.post(_RUNS, response_model=ScoreRunOut, status_code=201)
async def post_run(
    body: ScorecardRunCreate,
    project: Project = Depends(load_project),
    user: User = Depends(current_user),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> ScoreRunOut:
    """Start a scoring run, with the scorecards it names. Any member may; 409 with the reason."""
    return await start(body, project=project, user=user, store=store, settings=settings)


async def start(
    body: ScorecardRunCreate,
    *,
    project: Project,
    user: User,
    store: Store,
    settings: Settings,
) -> ScoreRunOut:
    """Start a run for the app or the published API; 409 with the reason when it cannot start."""
    scoring_input = body.scoring_input
    web = scoring_input if isinstance(scoring_input, WebScoringInput) else None
    document = scoring_input if isinstance(scoring_input, DocumentScoringInput) else None
    try:
        run, job = await start_run(
            store,
            settings,
            project,
            user.user_id,
            web.url if web else None,
            document_id=document.document_id if document else None,
            viewport=web.viewport if web else None,
            comparison_label=body.comparison_label,
            tier="premium" if body.judge_id == "premium" else "standard",
            judge_id=None if body.judge_id == "premium" else body.judge_id,
            quote_id=body.quote_id,
            scorecard_revision_ids=body.scorecard_revision_ids,
        )
    except RunRefusedError as e:
        raise HTTPException(409, str(e)) from e
    return await run_out(store, project.scope, run, job)


@router.get(_RUNS + "/{run_id}", response_model=ScoreRunDetailOut)
async def get_run(
    run_id: str, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> ScoreRunDetailOut:
    """One scoring run with its capture and every evaluation made so far. 404 if the project has no such run."""
    scope = project.scope
    run = await store.score_runs.get(scope, run_id)
    job = await store.jobs.get(scope, run.job_id) if run else None
    if run is None or job is None or not run.scorecard_revision_ids:
        raise HTTPException(404, NOT_FOUND_RUN)
    capture = await store.scoring_evidence.get(scope, run.evidence_id) if run.evidence_id else None
    evaluations = {item.scorecard_revision_id: item for item in await store.scorecard_evaluations.for_run(scope, run_id)}
    return ScoreRunDetailOut(
        **(
            await run_out(store, scope, run, job, {e.id: grading_agreement(e.sample_scores) for e in evaluations.values()})
        ).model_dump(),
        evidence=scoring_evidence_out(capture) if capture else None,
        evaluations=[
            evaluation_out(evaluations[scorecard_revision_id])
            for scorecard_revision_id in run.scorecard_revision_ids
            if scorecard_revision_id in evaluations
        ],
    )


@router.get(_RUNS + "/{run_id}/cover", response_class=Response)
async def run_cover(
    run_id: str,
    project: Project = Depends(load_project),
    store: Store = Depends(get_store),
    files: FileStore = Depends(get_files),
) -> Response:
    """Read the cover stored with this project's immutable evidence."""
    run = await store.score_runs.get(project.scope, run_id)
    capture = await store.scoring_evidence.get(project.scope, run.evidence_id) if run and run.evidence_id else None
    if capture is None or capture.cover_path is None:
        raise HTTPException(404, "This run has no cover.")
    return Response(
        await files.get_bytes(capture.cover_path),
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )
