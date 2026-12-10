# pyright: strict
"""Google Cloud Tasks as the queue.

Each task is an HTTP request Cloud Tasks will make, with retries, at the scheduled time. The
request is "run the worker job with these arguments" on the Cloud Run Admin API, so a task
runs as its own job execution: no web request is held open and nothing limits how long it runs
beyond the job's own timeout. Cloud Tasks signs the request with an access token for the
service account named here, which needs permission to run the job with overrides.

Retries by Cloud Tasks cover starting the job. A job that starts and then dies is covered by
the lease it held running out, and the sweep (see personascore.general.backend.worker).
"""

from __future__ import annotations

import json
from typing import Any

from personascore.general.backend.config import get_settings
from personascore.general.backend.work.tasks import Task

RUN_API = "https://run.googleapis.com/v2"
# The broad cloud-platform scope is what Google's APIs accept for an OAuth token; what the token may actually do
# is limited by the service account's IAM roles.
SCOPE = "https://www.googleapis.com/auth/cloud-platform"
# Cloud Tasks refuses a CreateTask call whose deadline is more than 30 seconds away. The client adds the timeout to
# the moment it sends the call, so a timeout of exactly 30 arrives a few milliseconds over and is refused at random;
# 20 leaves room for that, and creating a task normally takes well under a second.
CREATE_TIMEOUT_SECONDS = 20


def worker_args(task: Task) -> list[str]:
    """Arguments for the worker container.

    Overrides replace the job's own arguments entirely, so the module to run has to be repeated here (the job's
    command is `python`).
    """
    return [
        "-m",
        "personascore.general.backend.worker",
        "--task",
        task.name,
        "--payload",
        # sort_keys: the same payload always gives the same arguments.
        json.dumps(task.payload, sort_keys=True),
    ]


def queue_path() -> str:
    """The full resource name of the Cloud Tasks queue the settings name."""
    s = get_settings()
    return f"projects/{s.gcp_project}/locations/{s.work_region}/queues/{s.cloud_tasks_queue}"


def task_message(task: Task) -> dict[str, Any]:
    """The Cloud Tasks task for a task, as the fields of a `tasks_v2.Task`."""
    s = get_settings()
    job = f"projects/{s.gcp_project}/locations/{s.work_region}/jobs/{s.cloud_run_worker_job}"
    # Default to the app's runtime service account: infrastructure/setup.sh lets the app attach it to tasks and lets
    # Cloud Tasks mint tokens for it. The queue's retry policy (attempts, back-off) is set there too.
    account = s.cloud_tasks_service_account or f"app-runtime@{s.gcp_project}.iam.gserviceaccount.com"
    run_job = {"overrides": {"containerOverrides": [{"args": worker_args(task)}]}}
    message: dict[str, Any] = {
        "http_request": {
            "http_method": "POST",
            "url": f"{RUN_API}/{job}:run",
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(run_job).encode(),
            # An OAuth access token, not an OIDC id token: the target is a Google API (Cloud Run Admin), not a
            # Cloud Run service URL, and Google APIs authenticate with access tokens.
            "oauth_token": {"service_account_email": account, "scope": SCOPE},
        }
    }
    # Naming the task is how Cloud Tasks deduplicates: creating a task whose name is queued or was used recently
    # fails with AlreadyExists (see `put`). Unnamed tasks get a generated name and are never deduplicated.
    if task.dedupe_name:
        message["name"] = f"{queue_path()}/tasks/{task.dedupe_name}"
    if task.run_at is not None:
        message["schedule_time"] = task.run_at
    return message


class CloudTasksQueue:
    """The production queue: hands each task to Cloud Tasks, which runs it as a worker job execution."""

    def __init__(self) -> None:
        # Created on first put rather than here, so building the queue needs no credentials and no running loop.
        self._client = None

    async def _create(self, parent: str, message: dict[str, Any]) -> None:
        """Create one task through the Cloud Tasks API."""
        # Imported here so processes that never queue to the cloud don't pay for loading the client library.
        from google.cloud import tasks_v2  # noqa: PLC0415  # see above

        if self._client is None:
            self._client = tasks_v2.CloudTasksAsyncClient()
        await self._client.create_task(parent=parent, task=tasks_v2.Task(message), timeout=CREATE_TIMEOUT_SECONDS)  # pyright: ignore[reportUnknownMemberType]  # untyped client library

    async def put(self, task: Task) -> bool:
        """Queue the task. False for a duplicate; RuntimeError, with a short message, for any other failure."""
        from google.api_core.exceptions import AlreadyExists  # noqa: PLC0415  # cloud-only, like tasks_v2 above

        try:
            await self._create(queue_path(), task_message(task))
        except AlreadyExists:  # a task with this name is already queued, or ran recently
            return False
        except Exception as e:
            raise RuntimeError(f"Could not queue {task.name}: {str(e)[:300]}") from e
        return True
