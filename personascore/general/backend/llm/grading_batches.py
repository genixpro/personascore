# pyright: strict
"""Route each judge to its own asynchronous batch without holding a worker through the provider wait."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import aiohttp
import httpx
import httpx2
from google.genai.errors import APIError
from openai import APIConnectionError, APIStatusError

from personascore.general.backend.config import STANDARD_MODELS, Settings
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.llm.openai_batch import OpenAIGradingBatch
from personascore.general.backend.llm.vertex_batch import VertexGradingBatch
from personascore.ontology.backend.scope import ProjectScope

if TYPE_CHECKING:
    from personascore.general.backend.llm.batch_model import GradingBatchModel
    from personascore.general.backend.llm.runtime import LlmRun


class GradingBatches:
    """Three independently checkpointed jobs share one captured run. Pending submissions survive restarts."""

    def __init__(
        self, settings: Settings, scope: ProjectScope, run_id: str, judge: JudgeConfiguration | None = None
    ) -> None:
        models = tuple(dict.fromkeys(m.model for m in judge.models)) if judge else STANDARD_MODELS
        self.jobs = {
            model: (OpenAIGradingBatch if model == "gpt-6-luna" else VertexGradingBatch)(settings, scope, run_id, model)
            for model in models
        }
        self.models: dict[str, GradingBatchModel] = {}

    async def ready(self) -> bool:
        """Wait for each current round before replaying the cards against their completed responses."""
        # Finish every provider checkpoint before closing the clients on an exception.
        states = [await job.ready() for job in self.jobs.values()]
        return all(states)

    async def bind(self, llm: LlmRun, pdf: bytes) -> None:
        """Bind all three agents to their own durable rows before any grading call is made."""
        for name, job in self.jobs.items():
            if document := await job.document(pdf):
                llm.grading_files[name] = document
        self.models = {name: llm.use_grading_batch(name, job.state.results) for name, job in self.jobs.items()}

    async def submit(self) -> bool:
        """Start all needed provider jobs, finishing every checkpoint before propagating a failure."""
        pending = [self.jobs[name].submit(model.requests) for name, model in self.models.items() if model.requests]
        for result in await asyncio.gather(*pending, return_exceptions=True):
            if isinstance(result, BaseException):
                raise result
        return bool(pending)

    async def close(self) -> None:
        """Close all provider clients after the current worker delivery."""
        await asyncio.gather(*(job.close() for job in self.jobs.values()))


def batch_failure_status(error: Exception) -> int | None:
    """Which provider HTTP status the worker must handle, treating a dropped connection as unavailable."""
    if isinstance(error, APIError):
        return error.code
    if isinstance(error, APIStatusError):
        return error.status_code
    # Storage and transport clients expose their HTTP status separately from each provider SDK.
    if isinstance(error, aiohttp.ClientResponseError):
        return error.status
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code
    connection_errors = (
        APIConnectionError,
        aiohttp.ClientConnectionError,
        httpx.TransportError,
        httpx2.TransportError,
        TimeoutError,
    )
    if isinstance(error, connection_errors):
        return 503
    return None
