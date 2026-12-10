"""Jobs: which states count as still working, counting and finding a project's jobs, and expiring lost ones."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from personascore.general.backend.store import Store
from personascore.general.backend.store.store_testing import SCOPE, job
from personascore.ontology.backend.enums import JobKind, JobState
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope


@pytest.mark.unit
def test_a_job_is_active_until_it_is_done_or_has_failed():
    assert [job(state=s).active for s in (JobState.queued, JobState.running, JobState.done, JobState.failed)] == [
        True,
        True,
        False,
        False,
    ]


@pytest.mark.record_store
@pytest.mark.component
async def test_count_active_counts_only_unfinished_jobs_of_this_project(store: Store):
    await store.jobs.insert(SCOPE, job("job_1", state=JobState.queued))
    await store.jobs.insert(SCOPE, job("job_2", state=JobState.running))
    await store.jobs.insert(SCOPE, job("job_3", state=JobState.done))
    await store.jobs.insert(SCOPE, job("job_4", state=JobState.failed, error="The page could not be loaded."))
    other = ProjectScope(workspace_id=SCOPE.workspace_id, project_id="proj_other")
    await store.jobs.insert(other, job("job_5", project_id="proj_other"))
    assert await store.jobs.count_active(SCOPE, JobKind.score_run) == 2
    assert await store.jobs.count_active(other, JobKind.score_run) == 1


@pytest.mark.record_store
@pytest.mark.component
async def test_expire_fails_only_unfinished_jobs_queued_before_the_cutoff(store: Store):
    def at(minute: int) -> datetime:
        return datetime(2026, 3, 5, 10, minute, tzinfo=UTC)

    other = ProjectScope(workspace_id=SCOPE.workspace_id, project_id="proj_other")
    await store.jobs.insert(SCOPE, job("job_old", state=JobState.running, created_at=at(0)))
    await store.jobs.insert(SCOPE, job("job_new", state=JobState.running, created_at=at(30)))
    await store.jobs.insert(SCOPE, job("job_done", state=JobState.done, created_at=at(0)))
    await store.jobs.insert(other, job("job_theirs", project_id="proj_other", created_at=at(0)))

    expired = await store.jobs.expire(at(20), "Interrupted.", SCOPE)
    assert [j.id for j in expired] == ["job_old"]
    old = await store.jobs.get(SCOPE, "job_old")
    assert old is not None and (old.state, old.error) == (JobState.failed, "Interrupted.") and old.finished_at is not None
    for untouched, state in (("job_new", JobState.running), ("job_done", JobState.done)):
        kept = await store.jobs.get(SCOPE, untouched)
        assert kept is not None and (kept.state, kept.error) == (state, None)
    theirs = await store.jobs.get(other, "job_theirs")
    assert theirs is not None and theirs.state == JobState.queued, "a scoped expiry leaves other projects alone"

    # The sweep's form, without a scope, reaches every project.
    assert [j.id for j in await store.jobs.expire(at(20), "Interrupted.")] == ["job_theirs"]


@pytest.mark.record_store
@pytest.mark.component
async def test_jobs_are_counted_and_found_by_the_subject_they_work_on(store: Store):
    def at(minute: int) -> datetime:
        return datetime(2026, 3, 5, 10, minute, tzinfo=UTC)

    research = {"kind": JobKind.research}
    await store.jobs.insert(
        SCOPE, job("job_1", **research, target_id="per_1", state=JobState.failed, error="x", created_at=at(0))
    )
    await store.jobs.insert(SCOPE, job("job_2", **research, target_id="per_1", state=JobState.running, created_at=at(5)))
    await store.jobs.insert(SCOPE, job("job_3", **research, target_id="per_2", state=JobState.done, created_at=at(6)))
    await store.jobs.insert(SCOPE, job("job_4", target_id="per_1", created_at=at(7)))  # a scoring job: another kind

    assert await store.jobs.count_active(SCOPE, JobKind.research) == 1
    assert await store.jobs.count_active(SCOPE, JobKind.research, "per_1") == 1
    assert await store.jobs.count_active(SCOPE, JobKind.research, "per_2") == 0
    latest = await store.jobs.latest_for(SCOPE, JobKind.research, "per_1")
    assert latest is not None and latest.id == "job_2"
    assert await store.jobs.latest_for(SCOPE, JobKind.research, "per_never") is None
    by_subject = await store.jobs.latest_by_subject(SCOPE, JobKind.research)
    assert {subject: j.id for subject, j in by_subject.items()} == {"per_1": "job_2", "per_2": "job_3"}


@pytest.mark.record_store
@pytest.mark.component
async def test_count_since_spans_the_organization_s_projects_for_one_kind(store: Store):
    def at(hour: int) -> datetime:
        return datetime(2026, 3, 5, hour, tzinfo=UTC)

    other = ProjectScope(workspace_id=SCOPE.workspace_id, project_id="proj_other")
    stranger = ProjectScope(workspace_id="workspace_other", project_id="proj_theirs")
    await store.jobs.insert(SCOPE, job("job_1", kind=JobKind.research, created_at=at(8)))
    await store.jobs.insert(SCOPE, job("job_2", kind=JobKind.research, created_at=at(12)))
    await store.jobs.insert(other, job("job_3", kind=JobKind.research, project_id="proj_other", created_at=at(13)))
    await store.jobs.insert(SCOPE, job("job_4", created_at=at(13)))  # a scoring job
    await store.jobs.insert(
        stranger,
        job("job_5", kind=JobKind.research, workspace_id="workspace_other", project_id="proj_theirs", created_at=at(13)),
    )
    workspace = WorkspaceScope(workspace_id=SCOPE.workspace_id)
    assert await store.jobs.count_since(workspace, JobKind.research, at(10)) == 2
