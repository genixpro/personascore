"""Job progress and expiry: each change reaches the record and the right event topics, and lost jobs are failed."""

from __future__ import annotations

from datetime import timedelta

import pytest

from personascore.conftest import PROJECT_ID, USER_ID, WORKSPACE_ID
from personascore.general.backend import work
from personascore.general.backend.llm.llm_testing import replying, unreachable
from personascore.general.backend.store import Store
from personascore.general.backend.store.jobs import Job
from personascore.general.backend.store.store_testing import SCOPE, job
from personascore.general.backend.work import jobs
from personascore.general.backend.work.jobs import (
    INTERRUPTED,
    JOB_LIMIT,
    OUTAGE,
    UNEXPECTED,
    JobProgress,
    JobRefusedError,
    expire_lost_jobs,
    expire_stale_jobs,
    run_job,
    start_job,
)
from personascore.ontology.backend.enums import JobKind, JobState
from personascore.ontology.backend.stored import now

pytestmark = [pytest.mark.record_store, pytest.mark.component]


async def _topics(store: Store) -> list[set[str]]:
    return [set(e["topics"]) for e in await store.events.since(PROJECT_ID, 0, 50)]


async def test_progress_is_written_to_the_job_and_announced_under_its_kind_s_topics(store: Store):
    research = await store.jobs.insert(SCOPE, job("job_1", kind=JobKind.research, target_id="per_1"))
    llm, _ = replying(store=store)
    llm.cost_usd = 0.12345
    progress = JobProgress(store, research, llm)

    await progress.start("Searching the web")
    running = await store.jobs.get(SCOPE, "job_1")
    assert running is not None and (running.state, running.stage) == (JobState.running, "Searching the web")
    assert running.started_at is not None and running.cost_usd == 0.1235, "the cost so far rides on every update"

    await progress.set(done=1)
    await progress.finish()
    done = await store.jobs.get(SCOPE, "job_1")
    assert done is not None and (done.state, done.stage, done.done) == (JobState.done, "", 1)
    assert done.finished_at is not None
    assert await _topics(store) == [{"personas", "jobs"}] * 3


async def test_a_failure_is_recorded_with_its_reason(store: Store):
    scoring = await store.jobs.insert(SCOPE, job("job_1"))
    llm, _ = replying(store=store)
    await JobProgress(store, scoring, llm).fail("The page could not be captured.")
    failed = await store.jobs.get(SCOPE, "job_1")
    assert failed is not None and (failed.state, failed.error) == (JobState.failed, "The page could not be captured.")
    assert await _topics(store) == [{"score_runs", "jobs"}]


async def test_jobs_past_the_limit_are_failed_and_each_kind_s_screens_are_told(store: Store):
    old = now() - JOB_LIMIT - timedelta(minutes=1)
    await store.jobs.insert(SCOPE, job("job_run", state=JobState.running, created_at=old))
    await store.jobs.insert(SCOPE, job("job_res", kind=JobKind.research, target_id="per_1", created_at=old))
    await store.jobs.insert(SCOPE, job("job_fresh", state=JobState.running))

    expired = await expire_lost_jobs(store, SCOPE)
    assert sorted(j.id for j in expired) == ["job_res", "job_run"]
    for job_id in ("job_run", "job_res"):
        stale = await store.jobs.get(SCOPE, job_id)
        assert stale is not None and (stale.state, stale.error) == (JobState.failed, INTERRUPTED)
    fresh = await store.jobs.get(SCOPE, "job_fresh")
    assert fresh is not None and fresh.state == JobState.running
    assert sorted(await _topics(store), key=sorted) == sorted([{"score_runs", "jobs"}, {"personas", "jobs"}], key=sorted)


async def test_the_sweep_fails_lost_jobs_in_every_project(store: Store, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(jobs, "Store", lambda: store)
    await store.jobs.insert(SCOPE, job("job_stale", state=JobState.running, created_at=now() - JOB_LIMIT * 2))
    await expire_stale_jobs()
    stale = await store.jobs.get(SCOPE, "job_stale")
    assert stale is not None and (stale.state, stale.error) == (JobState.failed, INTERRUPTED)
    assert await _topics(store) == [{"score_runs", "jobs"}]


# ---------------------------------------------------------------------------- starting and running a simple job

KIND = JobKind.persona_suggestions


@work.task("test.simple_job")
async def _simple(workspace_id: str, project_id: str, job_id: str, url: str = "") -> None:
    """A task for `start_job` to queue; these tests never run it."""


async def _start(store: Store, subject: str = PROJECT_ID, cap: int = 5, **given: str) -> Job:
    return await start_job(store, SCOPE, KIND, subject, USER_ID, task="test.simple_job", total=2, daily_cap=cap, given=given)


async def test_starting_a_job_records_it_tells_its_screens_and_queues_the_task(store: Store, queue: work.MemoryQueue):
    started = await _start(store, url="https://acme.example")
    assert (started.kind, started.target_id, started.state) == (KIND, PROJECT_ID, JobState.queued)
    assert (started.total, started.created_by) == (2, USER_ID)
    assert await store.jobs.get(SCOPE, started.id) == started
    (queued,) = queue.named("test.simple_job")
    assert queued.payload == {
        "workspace_id": WORKSPACE_ID,
        "project_id": PROJECT_ID,
        "job_id": started.id,
        "url": "https://acme.example",
    }
    assert await _topics(store) == [{"personas", "jobs"}]


async def test_one_job_of_a_kind_works_on_a_subject_at_a_time(store: Store, queue: work.MemoryQueue):
    await _start(store)
    with pytest.raises(JobRefusedError, match="already running"):
        await _start(store)
    # Another subject is not held up, and a job lost to a restart stops blocking once it is past the limit.
    await _start(store, "proj_else")
    stale = job("job_stale", kind=KIND, target_id="per_9", state=JobState.running)
    await store.jobs.insert(SCOPE, stale.model_copy(update={"created_at": now() - JOB_LIMIT - timedelta(minutes=1)}))
    await _start(store, "per_9")
    assert len(queue.named("test.simple_job")) == 3


async def test_the_daily_cap_refuses_the_next_job_of_that_kind_only(store: Store, queue: work.MemoryQueue):
    await store.jobs.insert(SCOPE, job("job_done", kind=KIND, target_id="x", state=JobState.done))
    await store.jobs.insert(SCOPE, job("job_research", kind=JobKind.research, target_id="per_1", state=JobState.done))
    with pytest.raises(JobRefusedError, match="1 times in the last 24 hours"):
        await _start(store, cap=1)
    await _start(store, cap=2)
    assert len(queue.named("test.simple_job")) == 1


async def test_a_job_s_work_runs_once_and_every_failure_is_recorded_on_the_job(store: Store, queue: work.MemoryQueue):
    ran: list[str] = []

    async def finishes(running: Job, progress: JobProgress) -> None:
        ran.append(running.id)
        await progress.finish()

    async def breaks(running: Job, progress: JobProgress) -> None:
        raise RuntimeError("secret detail")

    async def calls_a_dead_model(running: Job, progress: JobProgress) -> None:
        raise (await _outage())

    llm, _ = replying(store=store)
    first = await _start(store)
    await run_job(store, llm, SCOPE, first.id, kind=KIND, work=finishes)
    # A second delivery of a finished job, a job of another kind and a missing job all do nothing.
    await run_job(store, llm, SCOPE, first.id, kind=KIND, work=finishes)
    await run_job(store, llm, SCOPE, first.id, kind=JobKind.research, work=finishes)
    await run_job(store, llm, SCOPE, "job_gone", kind=KIND, work=finishes)
    assert ran == [first.id]

    second = await _start(store)
    await run_job(store, llm, SCOPE, second.id, kind=KIND, work=breaks)
    broken = await store.jobs.get(SCOPE, second.id)
    # The exception's own text goes to the log, never to the user.
    assert broken is not None and (broken.state, broken.error) == (JobState.failed, UNEXPECTED)

    third = await _start(store)
    await run_job(store, llm, SCOPE, third.id, kind=KIND, work=calls_a_dead_model)
    down = await store.jobs.get(SCOPE, third.id)
    assert down is not None and (down.state, down.error) == (JobState.failed, OUTAGE)


async def _outage() -> Exception:
    """The error a model call raises when the model cannot be reached."""
    from pydantic_ai import Agent

    try:
        await unreachable().run(Agent(name="probe"), "hello", purpose="probe")
    except Exception as e:
        return e
    raise AssertionError("an unreachable model answered")


async def test_provider_batch_can_wait_past_the_normal_worker_deadline(store: Store):
    """Waiting for Vertex between deliveries must keep the job and its reserved credits active."""
    queued = now() - JOB_LIMIT * 2
    await store.jobs.insert(SCOPE, job("job_batch", created_at=queued, batch_deadline=now() + timedelta(days=1)))
    await expire_lost_jobs(store, SCOPE)
    current = await store.jobs.get(SCOPE, "job_batch")
    assert current is not None and current.active
