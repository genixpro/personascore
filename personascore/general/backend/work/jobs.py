# pyright: strict
"""Jobs as work in progress: writing down how far one has got, and failing those that have lost their worker.

A job (store/jobs.py) is the record a browser reads to show progress. Whatever does the work reports through
`JobProgress`, which also tells the project's event stream, so every kind of job shows progress the same way.
Work that stops without a word (a restart, a crash) would leave its job "running" for ever; `expire_lost_jobs`
fails any job older than the limit, on every sweep and whenever a module is about to start a new one.

Imported as its own module, never through the package: it needs the store, and the store needs the leases that
live in this package.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta

from personascore.general.backend.billing.usage import settle
from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.general.backend.store.jobs import Job, JobPatch
from personascore.general.backend.work.queue import enqueue, sweeper
from personascore.ontology.backend.enums import JobKind, JobState
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import now

log = logging.getLogger(__name__)

# A job that has not finished this long after it was queued has lost its worker. Generous: a capture is allowed
# two minutes, each persona's grading takes well under one, and a research run a few.
JOB_LIMIT = timedelta(minutes=15)

INTERRUPTED = "This was interrupted before it finished. Start it again."
OUTAGE = "The model could not be reached. Try again in a few minutes."
UNEXPECTED = "Something went wrong. Try again."

# What a browser is told has changed when a job of each kind moves (events/log.py): the kind's own screens, and
# anything that lists jobs.
_TOPICS: dict[JobKind, list[str]] = {
    JobKind.score_run: ["score_runs", "jobs"],
    JobKind.research: ["personas", "jobs"],
    JobKind.product_analysis: ["project", "jobs"],
    JobKind.persona_character: ["personas", "jobs"],
    JobKind.persona_suggestions: ["personas", "jobs"],
    JobKind.scorecard_draft: ["scorecards", "jobs"],
    JobKind.scorecard_avatar: ["scorecards", "jobs"],
    JobKind.content_optimization: ["content_optimizations", "jobs"],
}


def topics_of(kind: JobKind | str) -> list[str]:
    """The event topics a change to a job of this kind is announced under."""
    return _TOPICS[JobKind(kind)]


async def expire_lost_jobs(store: Store, scope: ProjectScope | None = None) -> list[Job]:
    """Fail every job past the limit, in one project or (with no scope, for the sweep alone) in all of them.

    Each expired job's project is told, under the topics of the job's own kind. Returns the jobs as they were.
    """
    checked_at = now()
    expired = await store.jobs.expire(checked_at - JOB_LIMIT, INTERRUPTED, scope, as_of=checked_at)
    told: set[tuple[str, str]] = set()
    for job in expired:
        # Stored models hold enum fields as plain values, so the kind is compared as its value.
        key = (job.project_id, JobKind(job.kind).value)
        if key not in told:
            told.add(key)
            await store.events.append(job.project_id, topics_of(job.kind))
    for hold in await store.wallet.outstanding(now() - JOB_LIMIT, scope):
        if hold.project_id:
            await settle(store, ProjectScope(hold.workspace_id, hold.project_id), hold.key)
    return expired


@sweeper
async def expire_stale_jobs() -> None:
    """On every sweep, fail the jobs that have outlived the limit, in every project."""
    await expire_lost_jobs(Store())


class JobProgress:
    """Writes one job's progress to its record and tells the project's event stream after each change."""

    def __init__(self, store: Store, job: Job, llm: LlmRun) -> None:
        self._store, self._llm = store, llm
        self._batch = job.batch_deadline is not None
        self._scope, self._job_id, self._topics = job.scope, job.id, topics_of(job.kind)

    async def set(self, **fields: object) -> None:
        """Set these fields on the job, with the cost of the model calls so far."""
        cost = await self._store.llm_calls.cost_for_job(self._scope, self._job_id) if self._batch else self._llm.cost_usd
        change = JobPatch.model_validate({**fields, "cost_usd": round(cost, 4)})
        await self._store.jobs.update(self._scope, self._job_id, change)
        if fields.get("finished_at"):
            await settle(self._store, self._scope, self._job_id)
        await self._store.events.append(self._scope.project_id, self._topics)

    async def start(self, stage: str) -> None:
        """Mark the job as running, on its first stage."""
        await self.set(state=JobState.running, started_at=now(), stage=stage)

    async def finish(self) -> None:
        """End the job as done."""
        await self.set(state=JobState.done, stage="", finished_at=now())

    async def fail(self, error: str) -> None:
        """End the job as failed, with the reason shown to the user."""
        await self.set(state=JobState.failed, error=error, stage="", finished_at=now())


# ---------------------------------------------------------------------------- starting and running a simple job


class JobRefusedError(Exception):
    """A job may not start. The message says why, in words for the user."""


async def start_job(
    store: Store,
    scope: ProjectScope,
    kind: JobKind,
    target_id: str,
    user_id: str,
    *,
    task: str,
    total: int,
    daily_cap: int,
    given: dict[str, str] | None = None,
) -> Job:
    """Record a job of `kind` on `target_id` and queue `task` to do it.

    The task is given `workspace_id`, `project_id` and `job_id`, and whatever else is in `given`. Raises JobRefusedError
    when a job of this kind is already at work on the subject, or the workspace has started `daily_cap` of this
    kind in the last 24 hours: the cap is the brake on model spend. For work with rules of its own (a scoring run,
    research), see its module.
    """
    # A job left unfinished by a restart must not block the next one for ever.
    await expire_lost_jobs(store, scope)
    if await store.jobs.count_active(scope, kind, target_id):
        raise JobRefusedError("This is already running. Wait for it to finish.")
    started = await store.jobs.count_since(
        WorkspaceScope(workspace_id=scope.workspace_id), kind, now() - timedelta(hours=24)
    )
    if started >= daily_cap:
        raise JobRefusedError(
            f"This workspace has started this {daily_cap} times in the last 24 hours, the most it can. Try again later."
        )
    job = Job(
        id=new_id("job"),
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        kind=kind,
        target_id=target_id,
        total=total,
        created_by=user_id,
    )
    await store.jobs.insert(scope, job)
    await store.events.append(scope.project_id, topics_of(kind))
    payload = {**(given or {}), "workspace_id": scope.workspace_id, "project_id": scope.project_id, "job_id": job.id}
    await enqueue(task, payload, dedupe=job.id)
    return job


async def run_job(
    store: Store,
    llm: LlmRun,
    scope: ProjectScope,
    job_id: str,
    *,
    kind: JobKind,
    work: Callable[[Job, JobProgress], Awaitable[None]],
) -> None:
    """Do a queued job's `work` and record how it ended.

    Every ending is recorded on the job, the failures included; nothing is raised for the queue to retry, because
    a retry of a job that has ended does nothing. `work` ends the job itself when it succeeds or has a reason of
    its own to fail; an outage or anything unexpected is ended here with a plain message.
    """
    job = await store.jobs.get(scope, job_id)
    # Not there (the project was reset), already over, or another kind's: a repeated or stray delivery.
    if job is None or not job.active or JobKind(job.kind) != kind:
        return
    progress = JobProgress(store, job, llm)
    try:
        await work(job, progress)
    except ModelUnavailable:
        log.warning("%s %s stopped: the model is unavailable", kind.value, job_id)
        await progress.fail(OUTAGE)
    except Exception:
        log.exception("%s %s failed", kind.value, job_id)
        await progress.fail(UNEXPECTED)
