# pyright: strict
"""Scoring runs: starting one, and the background job that captures the page and evaluates the selected scorecards.

A run is asked for by a route (`start_run`), which checks it may start, records it with a queued job, and queues
the task. The task (`score_run_task`) does the work through `execute_run`, which takes everything it touches as
arguments so tests can run it with a fake capturer and a scripted model.

The task may be delivered more than once (personascore.general.backend.work). It takes a lease on its run, and a
run whose job is already finished is left alone, so a second delivery does nothing.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import NAMESPACE_URL, uuid5

from personascore.general.backend.billing.usage import reserve
from personascore.general.backend.config import STANDARD_MODELS, STANDARD_PANEL, Settings, get_settings
from personascore.general.backend.llm.errors import BatchPendingError, ModelUnavailable
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import FileStore, Store, get_files
from personascore.general.backend.store.evaluations import CriterionResult, ScorecardEvaluation
from personascore.general.backend.store.jobs import Job
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import reference
from personascore.general.backend.store.score_runs import NativeSource, RunCard, RunPatch, ScoreRun
from personascore.general.backend.store.score_selection import ScoreSelectionError, select_scorecards
from personascore.general.backend.store.scorecards import ScorecardRevision
from personascore.general.backend.store.scoring_evidence import ScoringEvidence
from personascore.general.backend.store.wallet import Tier
from personascore.general.backend.web.guard import UrlRefusedError, check_url
from personascore.general.backend.work import enqueue, sweeper, task
from personascore.general.backend.work.jobs import JobProgress, expire_lost_jobs
from personascore.ontology.backend.enums import CaptureOutcome, JobKind, Viewport
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sids import SidKind
from personascore.ontology.backend.stored import now
from personascore.scorecards.backend.grading import GradingFailedError, grade
from personascore.sites.backend.capture import Capturer, take_capture
from personascore.sites.backend.document_intake import evidence_id_for_document
from personascore.sites.backend.remote import RemoteCapturer

if TYPE_CHECKING:
    from personascore.general.backend.llm.grading_batches import GradingBatches

log = logging.getLogger(__name__)

TASK = "scorecards.score_run"
OUTAGE = "The model could not be reached. Nothing is wrong with the page; try again in a few minutes."
UNEXPECTED = "Something went wrong while scoring. Try again."
CARD_GONE = "The run's scorecard could not be found."


@dataclass(frozen=True)
class Workbench:
    """Everything a run's work touches outside its own records, so a test can hand in fakes for each."""

    store: Store
    files: FileStore
    llm: LlmRun
    capturer: Capturer
    settings: Settings
    batch: GradingBatches | None = None


class RunRefusedError(Exception):
    """A scoring run may not start. The message says why, in words for the user."""


async def start_run(
    store: Store,
    settings: Settings,
    project: Project,
    user_id: str,
    url: str | None,
    *,
    document_id: str | None = None,
    tier: Tier = "standard",
    judge_id: str | None = None,
    quote_id: str | None = None,
    scorecard_revision_ids: list[str],
    capture: ScoringEvidence | None = None,
    viewport: Viewport | None = None,
    comparison_label: str | None = None,
) -> tuple[ScoreRun, Job]:
    """Keep preparation alive until the new run owns its immutable evidence."""
    if document_id is None:
        return await _start_run(
            store,
            settings,
            project,
            user_id,
            url,
            tier=tier,
            judge_id=judge_id,
            quote_id=quote_id,
            scorecard_revision_ids=scorecard_revision_ids,
            capture=capture,
            viewport=viewport,
            comparison_label=comparison_label,
        )
    async with store.leases.hold(f"document:{document_id}") as held:
        if held is None:
            raise RunRefusedError("Document preparation is busy. Try again.")
        if url or capture:
            raise RunRefusedError("Choose either a document or a web page.")
        # Only a released native capture may satisfy the submitted document ID.
        row = await store.documents.get(project.scope, document_id)
        prepared = (
            await store.scoring_evidence.get(project.scope, evidence_id_for_document(document_id))
            if row and row.state == "ready"
            else None
        )
        if row is None or prepared is None or prepared.document_id != document_id:
            raise RunRefusedError("Prepare the document in this project before scoring it.")
        return await _start_run(
            store,
            settings,
            project,
            user_id,
            url,
            capture=prepared,
            document=NativeSource(kind="document", document_id=document_id, filename=row.filename),
            viewport=viewport,
            comparison_label=comparison_label,
            tier=tier,
            judge_id=judge_id,
            quote_id=quote_id,
            scorecard_revision_ids=scorecard_revision_ids,
        )


async def _start_run(
    store: Store,
    settings: Settings,
    project: Project,
    user_id: str,
    url: str | None,
    *,
    tier: Tier = "standard",
    judge_id: str | None = None,
    quote_id: str | None = None,
    scorecard_revision_ids: list[str],
    capture: ScoringEvidence | None = None,
    document: NativeSource | None = None,
    viewport: Viewport | None = None,
    comparison_label: str | None = None,
) -> tuple[ScoreRun, Job]:
    """Validate and pin the selected revisions, reserve the quote, then enqueue a scoring job."""
    scope = project.scope
    page = None if document else (capture.url if capture is not None else url or project.product.url)
    if page is None and document is None:
        raise RunRefusedError("Give the address of the page to score.")
    # Local CLI evidence is already captured. Only a new browser fetch needs URL validation here.
    if capture is not None:
        if capture.scope != scope or capture.outcome != CaptureOutcome.ok:
            raise RunRefusedError("Choose a completed capture from this project.")
    elif page is not None:
        try:
            check_url(page)
        except UrlRefusedError as e:
            raise RunRefusedError(str(e)) from e
    try:
        cards = await select_scorecards(store, scope, scorecard_revision_ids)
    except ScoreSelectionError as e:
        raise RunRefusedError(str(e)) from e
    # A run left unfinished by a restart must not block the project for ever.
    await expire_lost_jobs(store, scope)
    if await store.jobs.count_active(scope, JobKind.score_run):
        raise RunRefusedError("A scoring run is already under way for this project.")
    if await store.score_runs.count_since(scope.workspace, now() - timedelta(hours=24)) >= settings.max_score_runs_per_day:
        raise RunRefusedError(
            f"This workspace has started {settings.max_score_runs_per_day} scoring runs in the last 24 hours, "
            "the most it can. Try again later."
        )
    run_id = new_id("run")
    quote = await reserve(
        store,
        settings,
        scope,
        "score",
        document.document_id if document else (page or ""),
        tier=tier,
        judge_id=judge_id,
        quote_id=quote_id,
        scorecard_revision_ids=[card.id for card in cards],
    )
    job_id = quote.job_id
    job = Job(
        id=job_id,
        quote_id=quote.id,
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        kind=JobKind.score_run,
        target_id=run_id,
        # One capture serves all selected scorecards.
        total=1 + len(cards),
        # Only a large Standard run waits for the cheaper provider batches; a smaller one is graded on demand.
        batch_deadline=now() + timedelta(days=7)
        if settings.deployment_preset not in ("local", "self-hosted")
        and tier == "standard"
        and len(cards) >= settings.grading_batch_min_cards
        and (
            all(entry.model in STANDARD_MODELS for entry in quote.judge.models)
            if quote.judge
            else quote.model == STANDARD_PANEL
        )
        else None,
        created_by=user_id,
    )
    run = ScoreRun(
        id=run_id,
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        job_id=job_id,
        url=page,
        evidence_id=capture.id if capture else None,
        viewport=None if document else (viewport or (capture.viewport if capture else Viewport.desktop)),
        comparison_label=comparison_label,
        document=document,
        has_cover=bool(capture and capture.cover_path),
        tier=tier,
        model=quote.model,
        effort=quote.effort,
        repeats=quote.repeats,
        judge=quote.judge,
        judge_id=quote.judge_id,
        judge_name=quote.judge_name,
        judge_revision=quote.judge_revision,
        price_version=quote.price_version,
        grading_criteria_per_call=quote.judge.criteria_per_call if quote.judge else settings.grading_criteria_per_call,
        passing_score=50 if all(card.calibration is not None for card in cards) else 60,
        scorecard_revision_ids=[card.id for card in cards],
        cards=[
            RunCard(
                scorecard_revision_id=card.id, scorecard_id=card.scorecard_id, name=card.name, version=card.revision_number
            )
            for card in cards
        ],
        created_by=user_id,
    )
    await store.jobs.insert(scope, job)
    await store.score_runs.insert(scope, run)
    await store.events.append(scope.project_id, ["score_runs", "jobs"])
    payload = {"workspace_id": scope.workspace_id, "project_id": scope.project_id, "run_id": run_id}
    await enqueue(TASK, payload, dedupe=run_id)
    return run, job


async def execute_run(bench: Workbench, scope: ProjectScope, run_id: str) -> None:
    """Do a queued run's work: capture the page and evaluate each selected card.

    Every ending is recorded on the job, including the failures; nothing is raised for the queue to retry, because
    a retry of a run whose job has ended does nothing.
    """
    store = bench.store
    run = await store.score_runs.get(scope, run_id)
    job = await store.jobs.get(scope, run.job_id) if run else None
    # Not there (the project was reset), or already finished or expired: a repeated delivery has nothing to do.
    if run is None or job is None or not job.active:
        return
    # Older persona-based jobs cannot resume as card-based jobs.
    progress = JobProgress(store, job, bench.llm)
    if not run.scorecard_revision_ids:
        await progress.fail("Start a new run with saved scorecards.")
        return
    try:
        await _execute(bench, scope, run, progress)
    except ModelUnavailable:
        log.warning("run %s stopped: the model is unavailable", run_id)
        await progress.fail(OUTAGE)
    except Exception as error:
        if bench.batch:
            from personascore.general.backend.llm.grading_batches import batch_failure_status  # noqa: PLC0415  # Worker only.

            status = batch_failure_status(error)
            if status is not None:
                if status in (408, 429) or status >= 500:
                    await progress.set(stage="Waiting for batch capacity")
                else:
                    log.exception("Provider refused grading batch for %s", run_id)
                    await progress.fail(OUTAGE)
                return
        log.exception("run %s failed", run_id)
        await progress.fail(UNEXPECTED)


async def _execute(bench: Workbench, scope: ProjectScope, run: ScoreRun, progress: JobProgress) -> None:
    store, files = bench.store, bench.files
    if bench.batch and not await bench.batch.ready():
        return
    if not run.evidence_id:
        await progress.start("Capturing the page")
    capture = await store.scoring_evidence.get(scope, run.evidence_id) if run.evidence_id else None
    # Replaying a job must grade its original PDF, including when the CLI supplied the evidence.
    if run.evidence_id and capture is None:
        await progress.fail("The capture pinned to this run was removed.")
        return
    if capture is None:
        if run.url is None or run.viewport is None:
            await progress.fail("The scoring evidence is unavailable.")
            return
        capture = await take_capture(store, files, scope, bench.capturer, url=run.url, viewport=run.viewport)
        await store.score_runs.update(
            scope, run.id, RunPatch(evidence_id=capture.id, has_cover=capture.cover_path is not None)
        )
    # Retain the original capture for every stage, including after a worker restart.
    if capture.outcome != CaptureOutcome.ok or capture.pdf_path is None:
        await progress.fail(capture.detail or "The page could not be captured.")
        return

    await _grade_cards(bench, scope, run, progress, capture, pdf_path=capture.pdf_path)


async def _grade_cards(
    bench: Workbench, scope: ProjectScope, run: ScoreRun, progress: JobProgress, capture: ScoringEvidence, *, pdf_path: str
) -> None:
    """Replay completed rows, collect outstanding rows across the panel, and persist each finished card."""
    store, files = bench.store, bench.files
    # A queue redelivery can resume after a capture or an individual evaluation was saved.
    pdf = await files.get_bytes(pdf_path)
    if bench.batch:
        await bench.batch.bind(bench.llm, pdf)
    saved = {
        evaluation.scorecard_revision_id: evaluation
        for evaluation in await store.scorecard_evaluations.for_run(scope, run.id)
    }
    summaries = list(run.cards)

    # Completed card summaries survive restarts, including a card that permanently failed.
    def completed() -> int:
        return 1 + sum(bool(item.evaluation_id or item.error) for item in summaries)

    await progress.set(done=completed())
    for index, summary in enumerate(summaries):
        await progress.set(stage=f"Scoring with {summary.name}")
        card = await store.scorecards.get(scope, summary.scorecard_revision_id)
        evaluation = saved.get(summary.scorecard_revision_id)
        # The same slot ID replays independently even when another card finishes first.
        if evaluation is None and card is not None:
            try:
                evaluation = await _evaluate(bench, scope, run, card, capture=capture, pdf=pdf)
            except BatchPendingError:
                continue
        # Save the summary only after its evaluation is durable so a replay can rebuild it.
        if evaluation is None:
            summaries[index] = summary.model_copy(update={"error": CARD_GONE})
        else:
            summaries[index] = RunCard(
                scorecard_revision_id=summary.scorecard_revision_id,
                scorecard_id=summary.scorecard_id,
                name=summary.name,
                version=summary.version,
                evaluation_id=evaluation.id,
                score=evaluation.score,
                low=evaluation.low,
                high=evaluation.high,
                error=evaluation.error,
            )
        # Persist the result before telling subscribers that another card finished.
        await store.score_runs.update(scope, run.id, RunPatch(cards=summaries))
        await progress.set(done=completed())
    if bench.batch and await bench.batch.submit():
        await progress.set(stage=f"Waiting for {run.repeats} batch grades per scorecard")
        return
    # Once no requests remain, the run succeeds if at least one panel member returned a score.
    if not any(result.score is not None for result in summaries):
        error = OUTAGE if any(result.error == OUTAGE for result in summaries) else "No scorecard produced a score."
        await progress.fail(error)
        return
    await progress.finish()


async def _evaluate(
    bench: Workbench,
    scope: ProjectScope,
    run: ScoreRun,
    card: ScorecardRevision,
    *,
    capture: ScoringEvidence,
    pdf: bytes,
) -> ScorecardEvaluation:
    """Grade one pinned card against the shared capture and record success or failure."""
    store, settings = bench.store, bench.settings
    settings = settings.model_copy(update={"grading_criteria_per_call": run.grading_criteria_per_call or len(card.criteria)})
    if run.model:
        settings = settings.model_copy(
            update={"model_analysis": run.model, "effort_analysis": run.effort, "grade_repeats": run.repeats}
        )
    # Grading failures are results for this card. Other selected cards can still score.
    criteria: list[CriterionResult] = []
    totals: list[float] = []
    error = None
    try:
        card_ref = await reference(store, scope, SidKind.scorecard, card.id)
        criteria, totals = await grade(
            bench.llm, settings, card, pdf=pdf, pages=capture.page_count, reference=card_ref, judge=run.judge
        )
    except GradingFailedError as exc:
        error = str(exc)
    except ModelUnavailable:
        error = OUTAGE
    # One deterministic id per card and run makes insertion safe on a repeated delivery.
    evaluation = ScorecardEvaluation(
        id=f"eval_{uuid5(NAMESPACE_URL, f'{run.id}/{card.id}').hex}",
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        run_id=run.id,
        scorecard_revision_id=card.id,
        evidence_id=capture.id,
        viewport=capture.viewport,
        model=settings.model_analysis,
        sample_scores=totals,
        score=round(sum(totals) / len(totals), 1) if totals else None,
        criterion_results=criteria,
        error=error,
    )
    return await store.scorecard_evaluations.insert_once(scope, evaluation)


@task(TASK)
async def score_run_task(workspace_id: str, project_id: str, run_id: str) -> None:
    """The queued task: run `execute_run` with the real file store, model and browser, under a lease on the run."""
    store, settings = Store(), get_settings()
    scope = ProjectScope(workspace_id=workspace_id, project_id=project_id)
    run = await store.score_runs.get(scope, run_id)
    if run is None:
        return
    async with store.leases.hold(f"score_run:{run_id}") as held:
        # Someone else is already working on this run: a duplicate delivery.
        if held is None:
            return
        llm = LlmRun(store, workspace_id=workspace_id, project_id=project_id, job_id=run.job_id)
        batch = None
        try:
            # A cloud worker has credentials and private network access. Only the isolated service opens pages.
            if settings.capture_origin:
                capturer = RemoteCapturer(settings.capture_origin)
            elif settings.capture_private_origin:
                capturer = RemoteCapturer(settings.capture_private_origin, shared_secret=settings.capture_shared_secret)
            elif settings.runtime_environment == "cloud" or settings.deployment_preset == "self-hosted":
                raise RuntimeError("Cloud workers require an isolated capture service.")
            else:
                from personascore.sites.backend.browser import BrowserCapturer  # noqa: PLC0415  # Local capture only.

                capturer = BrowserCapturer(sandboxed=not settings.capture_in_container)
            job = await store.jobs.get(scope, run.job_id)
            if job and job.active and job.batch_deadline:
                from personascore.general.backend.llm.grading_batches import GradingBatches  # noqa: PLC0415  # Worker only.

                batch = GradingBatches(settings, scope, run.id, run.judge)
            await execute_run(Workbench(store, get_files(), llm, capturer, settings, batch), scope, run_id)
        finally:
            if batch:
                await batch.close()
            await llm.aclose()


@sweeper
async def resume_grading_batches() -> None:
    """Wake outstanding runs, including a submission whose worker exited before it could request another delivery."""
    slot = int(now().timestamp()) // 60
    for job in await Store().jobs.waiting_batches():
        await enqueue(
            TASK,
            {"workspace_id": job.workspace_id, "project_id": job.project_id, "run_id": job.target_id},
            dedupe=f"{job.target_id}-batch-{slot}",
        )
