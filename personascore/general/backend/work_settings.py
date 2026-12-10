# pyright: strict
"""Installation settings owned by work."""

from typing import Literal

from pydantic import BaseModel, Field


class WorkSettings(BaseModel):
    """Settings declared in the `[work]` section."""

    work_backend: Literal["local", "memory", "database", "cloud_tasks"] = Field(
        default="local",
        description="How background work runs: `local` on this process's event loop, `memory` held for tests, "
        "`database` consumed by a separate worker, or `cloud_tasks` handed to Cloud Tasks, which starts the worker job.",
    )
    work_queue: str = Field(
        default="project-work", description="Cloud Tasks queue name when `work_backend` is `cloud_tasks`."
    )
    work_service_account: str | None = Field(
        default=None,
        description="Service account email Cloud Tasks uses to start the worker job. None means "
        "`app-runtime@<gcp_project>.iam.gserviceaccount.com`.",
    )
    worker_job: str = Field(
        default="personascore-worker", description="Cloud Run job that runs one task of background work."
    )


class CaptureCredentials(BaseModel):
    """Credential shared between the worker and its private capture service."""

    capture_shared_secret: str = Field(default="", repr=False, description="Bearer secret for the private capture service.")


class CaptureSettings(CaptureCredentials):
    """Settings declared in the `[capture]` section."""

    document_origin: str | None = Field(
        default=None, pattern=r"^https://[a-z0-9.-]+[.]run[.]app$", description="Private scanner and renderer origin."
    )
    local_document_port: int | None = Field(
        default=None, ge=1, le=65535, description="Loopback renderer port in local development."
    )
    quarantine_bucket: str | None = Field(default=None, description="Private unscanned document bucket.")
    capture_private_origin: str | None = Field(
        default=None, pattern=r"^https?://[a-zA-Z0-9.-]+(:[0-9]+)?$", description="Private single-server capture origin."
    )
    capture_origin: str | None = Field(
        default=None,
        pattern=r"^https://[a-z0-9-]+[.]([a-z0-9-]+[.])?run[.]app$",
        description="IAM-authenticated Cloud Run service used to isolate web captures.",
    )
    capture_in_container: bool = Field(
        default=False,
        description="Set where the capture browser runs inside a container: Chromium cannot set up its own sandbox "
        "there, so it starts without one and the container, with no credentials, is the sandbox.",
    )
