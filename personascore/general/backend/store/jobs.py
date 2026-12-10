# pyright: strict
"""Jobs: the `Job` model and its repository, `store.jobs`, for the `jobs` collection.

A job is the record of one piece of long-running work: what it is, how far it has got, what it cost and how it
ended. The work itself runs as a queued task (personascore.general.backend.work); the job is what the browser
reads to show progress, and what model calls are logged against.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.enums import JobKind, JobState
from personascore.ontology.backend.ids import id_pattern
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import StoredId, now

COLLECTION = "jobs"

# The states a job can still leave. A job in neither is over, and nothing changes it again.
ACTIVE = (JobState.queued, JobState.running)


class Job(ProjectDocument):
    """One piece of long-running work in a project. `created_at` is when it was queued."""

    id: Annotated[StoredId, id_pattern("job")] = Field(description="The job's id, stored as MongoDB's `_id`.")
    kind: JobKind = Field(description="What the job does.")
    quote_id: str | None = Field(default=None, description="Billing quote accepted for this job.")
    target_id: str = Field(description="The id of the record the job works on, e.g. the scoring run.")
    state: JobState = Field(default=JobState.queued, description="Where the job stands.")
    stage: str = Field(default="", description='What it is doing now, in words a user reads: "Capturing the page".')
    done: int = Field(default=0, ge=0, description="How many of the job's steps have finished.")
    total: int = Field(default=0, ge=0, description="How many steps the job has in all; 0 until that is known.")
    error: str | None = Field(default=None, description="Why the job failed, in plain language; None unless it did.")
    cost_usd: float = Field(default=0.0, ge=0, description="The estimated price of the model calls the job made so far.")
    created_by: str = Field(description="The ID of the user who started it.")
    batch_deadline: datetime | None = Field(default=None, description="Absolute deadline for a resumable provider batch.")
    started_at: datetime | None = Field(default=None, description="When work began (UTC); None while queued.")
    finished_at: datetime | None = Field(default=None, description="When it ended, done or failed (UTC).")

    @property
    def active(self) -> bool:
        """Whether the job is still queued or running."""
        return self.state in ACTIVE


class JobPatch(BaseModel):
    """Job progress fields written by the worker."""

    state: JobState = Field(default=JobState.queued, description="New job state.")
    stage: str = Field(default="", description="New progress description.")
    done: int = Field(default=0, ge=0, description="Completed work so far.")
    total: int = Field(default=0, ge=0, description="Expected work.")
    error: str | None = Field(default=None, description="Reason the job failed.")
    cost_usd: float = Field(default=0, ge=0, description="Estimated model cost so far.")
    started_at: datetime | None = Field(default=None, description="When the job started.")
    finished_at: datetime | None = Field(default=None, description="When the job ended.")


class JobRepository(ScopedRepository[Job]):
    """Reads and writes a project's jobs."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, Job)

    async def ensure_indexes(self) -> None:
        """The recurring batch sweep reads active jobs by their deadline."""
        await super().ensure_indexes()
        await self._coll.create_index([("state", 1), ("batch_deadline", 1)])

    async def for_ids(self, scope: ProjectScope, ids: list[str]) -> dict[str, Job]:
        """Load only progress records associated with this page of runs."""
        return {job.id: job for job in await self._find(scope, {"_id": {"$in": ids}})}

    async def count_active(self, scope: ProjectScope, kind: JobKind, target_id: str | None = None) -> int:
        """How many jobs of this kind are queued or running in the project, for one subject if one is named."""
        where: dict[str, object] = {"kind": kind.value, "state": {"$in": [s.value for s in ACTIVE]}}
        if target_id is not None:
            where["target_id"] = target_id
        return await self._count(scope, where)

    async def latest_for(self, scope: ProjectScope, kind: JobKind, target_id: str) -> Job | None:
        """The newest job of this kind on one subject, whatever its state; None if there has never been one."""
        found = await self._find(scope, {"kind": kind.value, "target_id": target_id}, newest_first=True)
        return found[0] if found else None

    async def latest_by_subject(
        self, scope: ProjectScope, kind: JobKind, subjects: list[str] | None = None
    ) -> dict[str, Job]:
        """The newest job of this kind on each subject in the project, by subject id."""
        if subjects is not None:
            return await self._latest_by(scope, "target_id", subjects, {"kind": kind.value})
        latest: dict[str, Job] = {}
        # Oldest first, so a later job on the same subject replaces the earlier one.
        for job in await self._find(scope, {"kind": kind.value}):
            latest[job.target_id] = job
        return latest

    async def count_since(self, scope: WorkspaceScope, kind: JobKind, since: datetime) -> int:
        """How many jobs of this kind the whole workspace has started since `since`, for a daily cap.

        The one read here that spans projects: the cap is the workspace's, and the count reveals nothing of
        any project's contents.
        """
        return await self._coll.count_documents({**scope.filter(), "kind": kind.value, "created_at": {"$gte": since}})

    async def waiting_batches(self) -> list[Job]:
        """System sweep only: resume each batch under its own job's project scope and lease."""
        docs = await self._coll.find({"batch_deadline": {"$gt": now()}, "state": {"$in": list(ACTIVE)}}).to_list()
        return [Job.model_validate(doc) for doc in docs]

    async def expire(
        self, cutoff: datetime, error: str, scope: ProjectScope | None = None, *, as_of: datetime | None = None
    ) -> list[Job]:
        """Fail every job still queued or running that was queued before `cutoff`; returns them as they were.

        Work that outlives its limit has lost its worker (a restart, a crash), and would otherwise show as
        running for ever and block the next run. With a scope only that project's jobs are touched. Without one
        every project's are: that form is for the periodic sweep alone, which acts for the system, not a caller,
        and returns each job only so its own project's event stream can be told.
        """
        checked_at = as_of or now()
        active = {"$in": [s.value for s in ACTIVE]}
        where = {
            "state": active,
            "$or": [
                {"batch_deadline": None, "created_at": {"$lt": cutoff}},
                {"batch_deadline": {"$lte": checked_at, "$ne": None}},
            ],
        } | (scope.filter() if scope else {})
        docs = await self._coll.find(where).to_list()
        if docs:
            # Matched on state again, so a job that finished between the two steps keeps its real ending.
            await self._coll.update_many(
                {"_id": {"$in": [d["_id"] for d in docs]}, "state": active},
                {"$set": {"state": JobState.failed.value, "error": error, "finished_at": checked_at}},
            )
        return [Job.model_validate(d) for d in docs]
