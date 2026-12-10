# pyright: strict
"""OpenAI's native Responses Batch transport for Luna, with a per-project replay manifest."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from openai import AsyncOpenAI
from pydantic import BaseModel, Field
from pydantic_ai import UploadedFile

from personascore.general.backend.llm.batch_model import BatchRow
from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.llm.vertex_batch import BatchManifest
from personascore.general.backend.store.files import GcsFileStore, project_folder

if TYPE_CHECKING:
    from personascore.general.backend.config import Settings
    from personascore.ontology.backend.scope import ProjectScope


class ResponseBody(BaseModel):
    """OpenAI wraps each Responses result with its HTTP status."""

    status_code: int = Field(description="Per-row HTTP result.")
    body: dict[str, object] = Field(description="Completed response or API error.")


class ResultLine(BaseModel):
    """Line in either the job's output file or its error file."""

    custom_id: str = Field(description="Stable grading slot.")
    response: ResponseBody | None = Field(default=None, description="HTTP result when executed.")
    error: dict[str, object] | None = Field(default=None, description="Batch scheduling or expiry error.")


class OpenAIGradingBatch:
    """Resume the same Luna job across worker deliveries and retry only failed slots."""

    def __init__(self, settings: Settings, scope: ProjectScope, run_id: str, model: str) -> None:
        self.client = AsyncOpenAI(api_key=settings.openai_api_key, max_retries=0)
        bucket = settings.gcs_bucket if settings.artifact_store_backend == "gcs" else settings.grading_batch_bucket
        self.files = GcsFileStore(bucket or f"{settings.vertex_project()}-personascore-artifacts")
        self.manifest = project_folder(scope.workspace_id, scope.project_id) + f"grading/{run_id}/{model}/manifest.json"
        self.run_id = run_id
        self.state = BatchManifest()

    async def document(self, pdf: bytes) -> UploadedFile:
        """Upload the shared PDF once so panel size does not inflate the batch input file."""
        if not self.state.pdf_file:
            upload = await self.client.files.create(
                file=("capture.pdf", pdf), purpose="user_data", expires_after={"anchor": "created_at", "seconds": 604800}
            )
            self.state.pdf_file = upload.id
            await self.save()
        return UploadedFile(file_id=self.state.pdf_file, provider_name="openai", media_type="application/pdf")

    async def close(self) -> None:
        """Close the provider and scoped artifact store on their owning loop."""
        await self.client.close()
        await self.files.close()

    async def save(self) -> None:
        """Save a new checkpoint only after its provider artifact exists."""
        await self.files.put_bytes(self.manifest, self.state.model_dump_json().encode(), "application/json")

    async def submit(self, requests: dict[str, str]) -> None:
        """Persist the file ID before submission so a restart can adopt a batch by that immutable ID."""
        if not self.state.input_file:
            lines = [
                json.dumps({"custom_id": key, "method": "POST", "url": "/v1/responses", "body": json.loads(body)})
                for key, body in requests.items()
            ]
            data = ("\n".join(lines) + "\n").encode()
            upload = await self.client.files.create(
                file=("grades.jsonl", data), purpose="batch", expires_after={"anchor": "created_at", "seconds": 604800}
            )
            self.state.input_file = upload.id
            self.state.expected = list(requests)
            await self.save()
        else:
            # Creation may already have succeeded on a previous delivery before the handle was saved.
            async for batch in self.client.batches.list(limit=100):
                if batch.input_file_id == self.state.input_file:
                    self.state.job = batch.id
                    await self.save()
                    return
        batch = await self.client.batches.create(
            input_file_id=self.state.input_file,
            endpoint="/v1/responses",
            completion_window="24h",
            metadata={"run": self.run_id, "round": str(self.state.round)},
            extra_headers={"Idempotency-Key": f"{self.run_id}-{self.state.round}"},
        )
        self.state.job = batch.id
        await self.save()

    async def ready(self) -> bool:
        """Join output and error files by slot, including expired rows and partially completed jobs."""
        if await self.files.exists(self.manifest):
            self.state = BatchManifest.model_validate_json(await self.files.get_bytes(self.manifest))
        if not self.state.job:
            return True
        batch = await self.client.batches.retrieve(self.state.job)
        if batch.status in ("failed", "cancelled"):
            raise ModelUnavailable(f"OpenAI Batch ended with {batch.status}")
        if batch.status not in ("completed", "expired"):
            return False
        # Save everything needed to replay before forgetting the completed provider job.
        received: dict[str, BatchRow] = {}
        for file in (batch.output_file_id, batch.error_file_id):
            if file:
                for raw in (await self.client.files.content(file)).content.splitlines():
                    line = ResultLine.model_validate_json(raw)
                    if line.custom_id not in self.state.expected or line.custom_id in received:
                        raise ValueError("Unexpected or duplicate OpenAI batch row")
                    # Only HTTP 200 rows can be decoded as Responses output.
                    ok = line.response and line.response.status_code == 200
                    received[line.custom_id] = BatchRow.model_validate(
                        {
                            "custom_id": line.custom_id,
                            "response": line.response.body if ok and line.response else {},
                            "status": None if ok else "OpenAI failed this grading request",
                        }
                    )
        for key in self.state.expected:
            self.state.results[key] = received.get(key) or BatchRow(custom_id=key, status="Missing OpenAI result")
        self.state.job = self.state.input_file = None
        self.state.expected = []
        self.state.round += 1
        await self.save()
        return True
