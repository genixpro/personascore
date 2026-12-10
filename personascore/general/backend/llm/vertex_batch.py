# pyright: strict
"""Durable Vertex partner-model batches. One manifest belongs to one tenant's scoring run.

Vertex owns the long wait. Workers save each job handle, return to the queue, and read its immutable outputs on
a subsequent delivery. The stable display name recovers a submission interrupted before the handle was saved.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from pydantic_ai import UploadedFile

from personascore.general.backend.llm.batch_model import BatchRow
from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.store.files import GcsFileStore

if TYPE_CHECKING:
    from personascore.general.backend.config import Settings
    from personascore.ontology.backend.scope import ProjectScope


class BatchManifest(BaseModel):
    """Compact state between deliveries; echoed PDFs stay out of Mongo and out of subsequent requests."""

    round: int = Field(default=0, description="Index of the current submission for this run.")
    job: str | None = Field(default=None, description="Provider resource name while a batch is outstanding.")
    pdf_file: str | None = Field(default=None, description="Reusable provider file for the immutable capture.")
    input_file: str | None = Field(default=None, description="Uploaded provider file for crash recovery.")
    expected: list[str] = Field(default_factory=list, description="Row IDs to check when the current batch completes.")
    results: dict[str, BatchRow] = Field(default_factory=dict, description="Completed and failed rows keyed by ID.")


class VertexGradingBatch:
    """Submit and collect a run's rows in its own private artifact prefix."""

    def __init__(self, settings: Settings, scope: ProjectScope, run_id: str, model: str) -> None:
        bucket = settings.gcs_bucket if settings.artifact_store_backend == "gcs" else settings.grading_batch_bucket
        self.files = GcsFileStore(bucket or f"{settings.gcp_project}-personascore-artifacts")
        self.prefix = f"workspaces/{scope.workspace_id}/projects/{scope.project_id}/grading/{run_id}/{model}/"
        self.run_id = f"{run_id}-{model}"
        self.model = model
        self.client = genai.Client(
            vertexai=True,
            project=settings.gcp_project,
            location=settings.gemini_location if model.startswith("gemini-") else settings.grading_batch_region,
        )
        self.state = BatchManifest()

    async def document(self, pdf: bytes) -> UploadedFile | None:
        """Gemini reads the private capture via GCS. Vertex Claude accepts the inline PDF."""
        if not self.model.startswith("gemini-"):
            return None
        key = self.prefix + "capture.pdf"
        if not await self.files.exists(key):
            await self.files.put_bytes(key, pdf, "application/pdf")
        return UploadedFile(
            file_id=f"gs://{self.files.bucket}/{key}", provider_name="google-cloud", media_type="application/pdf"
        )

    async def close(self) -> None:
        """Close the SDK and object store on the event loop that used them."""
        await self.client.aio.aclose()
        await self.files.close()

    @property
    def manifest(self) -> str:
        """The stable key used by all workers processing this run."""
        return self.prefix + "manifest.json"

    async def save(self) -> None:
        """Atomically replace the manifest only after the referenced objects are durable."""
        await self.files.put_bytes(self.manifest, self.state.model_dump_json().encode(), "application/json")

    async def ready(self) -> bool:
        """Load durable results; return false when the provider still owns the current round."""
        if await self.files.exists(self.manifest):
            self.state = BatchManifest.model_validate_json(await self.files.get_bytes(self.manifest))
        if not self.state.job:
            return True
        job = await self.client.aio.batches.get(name=self.state.job)
        if job.state in (types.JobState.JOB_STATE_SUCCEEDED, types.JobState.JOB_STATE_PARTIALLY_SUCCEEDED):
            await self._collect(job)
            return True
        # Only terminal states consume the run; queued and running jobs need another delivery.
        if job.state in (
            types.JobState.JOB_STATE_FAILED,
            types.JobState.JOB_STATE_CANCELLED,
            types.JobState.JOB_STATE_EXPIRED,
            types.JobState.JOB_STATE_PAUSED,
        ):
            raise ModelUnavailable(f"Vertex grading batch ended with {job.state}: {job.error}")
        return False

    async def _collect(self, job: types.BatchJob) -> None:
        """Join shuffled and sharded results by ID, marking missing rows as failed for bounded retries."""
        output = job.output_info.gcs_output_directory if job.output_info else None
        folder = f"{self.prefix}{self.state.round}/output/"
        root = f"gs://{self.files.bucket}/"
        if not output or not (output.rstrip("/") + "/").startswith(root + folder):
            raise ValueError("Vertex returned an unexpected grading output location")
        # The provider can shard and reorder rows. Use the manifest as the authoritative join.
        expected = set(self.state.expected)
        received: dict[str, BatchRow] = {}
        for path in await self.files.list_jsonl(output.removeprefix(root).rstrip("/") + "/"):
            if "/incremental_predictions/" in path:
                continue
            for line in (await self.files.get_bytes(path)).splitlines():
                row = BatchRow.model_validate_json(line)
                if row.custom_id not in expected or row.custom_id in received:
                    raise ValueError("Unexpected or duplicate grading batch result")
                received[row.custom_id] = row
        # A partial batch can omit failed inputs entirely. Feed those through the normal retry budget.
        for key in expected - received.keys():
            received[key] = BatchRow(custom_id=key, status="Provider returned no result for this row")
        self.state.results.update(received)
        self.state.expected = []
        self.state.job = None
        self.state.round += 1
        await self.save()

    async def submit(self, requests: dict[str, str]) -> None:
        """Adopt a previously submitted round or submit the collected agent requests exactly once under the run lease."""
        label = f"pscore-{self.run_id}-{self.state.round}"
        jobs = await self.client.aio.batches.list(config=types.ListBatchJobsConfig(filter=f'display_name="{label}"'))
        prior = next((job for job in jobs.page if job.display_name == label), None)
        folder = f"{self.prefix}{self.state.round}/"
        if prior is None:
            gemini = self.model.startswith("gemini-")
            id_field = "key" if gemini else "custom_id"
            rows = (json.dumps({id_field: key, "request": json.loads(body)}) + "\n" for key, body in requests.items())
            await self.files.put_bytes(folder + "input.jsonl", "".join(rows).encode(), "application/jsonl")
            # The model and input ID field must match Vertex's publisher-specific contract.
            uri = f"gs://{self.files.bucket}/{folder}"
            prior = await self.client.aio.batches.create(
                model=self.model if gemini else f"publishers/anthropic/models/{self.model}",
                src=uri + "input.jsonl",
                config=types.CreateBatchJobConfig(display_name=label, dest=uri + "output/"),
            )
        # Record the provider handle after creation so an interrupted submission can be adopted by name.
        if not prior.name:
            raise ValueError("Vertex did not return a grading batch ID")
        self.state.job = prior.name
        self.state.expected = list(requests)
        await self.save()
