# pyright: strict
"""Claude and Gemini on Vertex AI through Pydantic AI: the model a run's agents call, and how every call is run.

Agents are defined once, at module level beside the code that uses them, with no model of their own. A pipeline
run creates one `LlmRun` and passes it down; `LlmRun.run(agent, ...)` supplies the model and adds what every call
needs, so no agent can forget it:
  - the call log (ledger.py), with the run's project, run id and the call's purpose;
  - retries of transient failures, owned here and only here: the Anthropic SDK's own retries are off, so each
    attempt is visible to the log;
  - the outage mapping (errors.py), so the pipeline backs off instead of blaming a file.

The model never does arithmetic and never writes to the graphs; callers verify what it returns before anything is
stored. Tests replace the model (llm_testing.py) and can never reach Vertex: conftest sets
`pydantic_ai.models.ALLOW_MODEL_REQUESTS = False`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass
from hashlib import sha256
from typing import TYPE_CHECKING, Any, TypeVar, cast

import pydantic_ai
from google.genai.errors import APIError
from google.genai.types import Content, CreateCachedContentConfig, Part
from pydantic_ai import Agent, AgentRunResult, ModelSettings, UploadedFile, UsageLimits, UserContent
from pydantic_ai.capabilities import RetryOnModelErrors
from pydantic_ai.embeddings.base import EmbeddingModel
from pydantic_ai.embeddings.google import GoogleEmbeddingModel, GoogleEmbeddingSettings
from pydantic_ai.exceptions import ModelConnectionError, ModelHTTPError
from pydantic_ai.models import Model
from pydantic_ai.models.google import GoogleModel, GoogleModelSettings
from pydantic_ai.output import OutputSpec
from pydantic_ai.profiles.anthropic import AnthropicEffort

from personascore.general.backend.config import get_settings
from personascore.general.backend.llm.calls import LlmCall
from personascore.general.backend.llm.errors import as_unavailable
from personascore.general.backend.llm.gemini import gemini_model, google_cloud_provider, is_gemini
from personascore.general.backend.llm.ledger import CallInfo, call_log, log_embedding
from personascore.general.backend.store import Store

if TYPE_CHECKING:
    from anthropic.lib.vertex import AsyncAnthropicVertex

    from personascore.general.backend.llm.batch_model import BatchRow, GradingBatchModel

# Pydantic AI prints an advert for its hosted tracing on the first run. Our traces stay in our own log (ledger.py).
pydantic_ai.BANNER_ENABLED = False

OutputT = TypeVar("OutputT")
DepsT = TypeVar("DepsT", bound="CallInfo")

# How many times one request is tried before it counts as an outage. Five, as before the move to Pydantic AI (the
# Anthropic SDK's `max_retries=4` was one try and four retries); pydantic-ai waits 1 s, then 2, 4 and 8 s between them.
ATTEMPTS = 5
log = logging.getLogger(__name__)


__all__ = ["ATTEMPTS", "CallInfo", "CallSettings", "LlmRun"]


@dataclass(frozen=True)
class CallSettings:
    """How one call should be made, in terms every provider understands; LlmRun turns it into that provider's settings.

    On Claude, effort is `output_config.effort` and each `cache_*` flag places one of Anthropic's cache breakpoints.
    On Gemini, effort is the thinking level, and caching is left to Gemini's own implicit prompt caching.
    """

    max_tokens: int
    effort: AnthropicEffort
    cache_instructions: bool = False
    cache_tool_definitions: bool = False
    cache_messages: bool = False
    cache_document: bool = False
    cached_content: str | None = None

    def for_model(self, model: Model) -> ModelSettings:
        """The provider settings for `model`; a test model gets only the output limit."""
        from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings  # noqa: PLC0415  # Worker only.
        from pydantic_ai.models.openai import OpenAIResponsesModel, OpenAIResponsesModelSettings  # noqa: PLC0415
        from pydantic_ai.models.wrapper import WrapperModel  # noqa: PLC0415  # Worker only.

        if isinstance(model, WrapperModel):
            model = model.wrapped
        if isinstance(model, OpenAIResponsesModel) and model.model_name.startswith("gpt-"):
            openai = OpenAIResponsesModelSettings(max_tokens=self.max_tokens, thinking=self.effort)
            if self.cache_document:
                openai["openai_prompt_cache_options"] = {"mode": "explicit"}
            return openai
        if isinstance(model, AnthropicModel):
            claude = AnthropicModelSettings(max_tokens=self.max_tokens, anthropic_effort=self.effort)
            # Set only when asked, so a call that caches nothing sends exactly what it did before caching existed.
            if self.cache_instructions:
                claude["anthropic_cache_instructions"] = True
            if self.cache_tool_definitions:
                claude["anthropic_cache_tool_definitions"] = True
            if self.cache_messages:
                claude["anthropic_cache_messages"] = True
            return claude
        if isinstance(model, GoogleModel):
            # Gemini's thinking levels stop at "high"; Claude's two levels above it map onto it.
            level = "high" if self.effort in ("xhigh", "max") else self.effort
            google = GoogleModelSettings(max_tokens=self.max_tokens, thinking=level)
            if self.cached_content:
                google["google_cached_content"] = self.cached_content
            return google
        return ModelSettings(max_tokens=self.max_tokens)


class LlmRun:
    """One pipeline run's access to the model, and the running totals of the tokens it used.

    Create it on the event loop that will use it and `aclose()` it on the same loop: its HTTP connections belong to
    that loop. `store`, `workspace_id`, `project_id` and `job_id` identify where calls are logged.
    Logging requires a store.
    `vertex`, `model` and `retry` are for tests (llm_testing.py).
    """

    def __init__(
        self,
        store: Store | None = None,
        *,
        workspace_id: str | None = None,
        project_id: str | None = None,
        job_id: str | None = None,
        record_call: Callable[[LlmCall], Awaitable[None]] | None = None,
        vertex: AsyncAnthropicVertex | None = None,
        model: Model | None = None,
        retry: RetryOnModelErrors[Any] | None = None,
    ) -> None:
        self.settings = get_settings()
        self.store, self.workspace_id, self.project_id, self.job_id = store, workspace_id, project_id, job_id
        self.record_call = store.llm_calls.record if store is not None else record_call
        self._direct_clients = AsyncExitStack()
        self._openai = None
        self._vertex = vertex
        self._fixed_model = model  # a test double used for every agent, whatever model name it asks for
        self._models: dict[str, Model] = {}
        self.grading_files: dict[str, UploadedFile] = {}
        self.grading_batched = False
        self._grading_caches: dict[tuple[str, bytes, str], str | None] = {}
        self._embedding_provider = None
        self._embedding_model: EmbeddingModel | None = None
        self._retry = retry or RetryOnModelErrors(max_attempts=ATTEMPTS)
        # Uncached input and output, summed by the call log; the pipeline copies them into the run's stats.
        self.input_tokens = 0
        self.output_tokens = 0
        # The estimated price of every answered request (genai-prices), summed by the call log; evals report it.
        self.cost_usd = 0.0
        self.closed = False

    def model(self, name: str) -> Model:
        """The model called `name`, on this run's one Vertex client."""
        if self._fixed_model is not None:
            return self._fixed_model
        if ":" in name and name not in self._models:
            from personascore.general.backend.llm.direct import direct_model  # noqa: PLC0415 -- worker-only SDKs

            self._models[name] = direct_model(name, self.settings, self._direct_clients)
        if name.startswith("gpt-") and name not in self._models:
            from openai import AsyncOpenAI  # noqa: PLC0415  # Worker only.
            from pydantic_ai.models.openai import OpenAIResponsesModel  # noqa: PLC0415
            from pydantic_ai.providers.openai import OpenAIProvider  # noqa: PLC0415

            if self._openai is None:
                self._openai = AsyncOpenAI(api_key=self.settings.openai_api_key, max_retries=0)
            self._models[name] = OpenAIResponsesModel(name, provider=OpenAIProvider(openai_client=self._openai))
        if name not in self._models and is_gemini(name):
            self._models[name] = gemini_model(name, self.settings)
        if name not in self._models:
            # Only a worker making a Claude call needs the SDK and its generated model classes.
            from anthropic.lib.vertex import AsyncAnthropicVertex  # noqa: PLC0415
            from pydantic_ai.models.anthropic import AnthropicModel  # noqa: PLC0415
            from pydantic_ai.providers.anthropic import AnthropicProvider  # noqa: PLC0415

            if self._vertex is None:
                self._vertex = AsyncAnthropicVertex(
                    project_id=self.settings.vertex_project(),
                    region=self.settings.vertex_region,
                    # Retries belong to RetryOnModelErrors (see the module docstring), so each attempt is logged.
                    max_retries=0,
                    access_token=self.settings.vertex_access_token or None,
                )
            self._models[name] = AnthropicModel(name, provider=AnthropicProvider(anthropic_client=self._vertex))
        return self._models[name]

    def use_grading_batch(self, name: str, results: dict[str, BatchRow]) -> GradingBatchModel:
        """Route this judge exclusively through its provider's batch records for the worker delivery."""
        from personascore.general.backend.llm.batch_model import GradingBatchModel  # noqa: PLC0415  # Worker only.

        batch = GradingBatchModel(self.model(name), results)
        self._models[name] = batch
        self.grading_batched = True
        return batch

    async def grading_document_cache(self, name: str, pdf: bytes, instructions: str) -> str | None:
        """Reuse a run's managed Vertex cache across cards. Batch and smaller captures use implicit caching."""
        if self.grading_batched or ":" in name or not is_gemini(name):
            return None
        model = self.model(name)
        if not isinstance(model, GoogleModel):
            return None
        key = (name, sha256(pdf).digest(), instructions)
        if key not in self._grading_caches:
            try:
                cache = await model.client.aio.caches.create(
                    model=name,
                    config=CreateCachedContentConfig(
                        contents=[Content(role="user", parts=[Part.from_bytes(data=pdf, mime_type="application/pdf")])],
                        system_instruction=instructions,
                        ttl="1200s",
                    ),
                )
            except APIError as exc:
                # Cache eligibility and availability affect price, not whether the document can be judged.
                log.info("Managed grading cache unavailable for %s (status %s)", name, exc.code)
                self._grading_caches[key] = None
            else:
                self._grading_caches[key] = cache.name
        return self._grading_caches[key]

    async def run(
        self,
        agent: Agent[DepsT, OutputT],
        prompt: str | Sequence[UserContent],
        *,
        purpose: str,
        deps: DepsT | None = None,
        model: str | None = None,
        call: CallSettings | None = None,
        limits: UsageLimits | None = None,
        output_type: OutputSpec[Any] | None = None,
    ) -> AgentRunResult[OutputT]:
        """Run `agent` on `prompt` with this run's model, retries and call log.

        `purpose` names the call in the log (e.g. "extract:CIM.pdf"). `deps` is needed only by an agent whose deps
        are a `CallInfo` subclass; others get a plain `CallInfo`. `model` defaults to the extraction model, and `call`
        says how to make the call, turned into the chosen model's own settings. `output_type` replaces the agent's
        own answer shape for this one call, for an agent whose shape is only known when it runs: content written to a
        founder's format (improvements/backend/generating.py). It must produce what the agent is declared to return.

        Raises `ModelUnavailable` for an outage (errors.py); every other failure propagates as itself.
        """
        # An agent with no deps of its own gets a plain CallInfo. The cast is safe: such agents are declared with
        # `deps_type=CallInfo` (or none), and a subclass's agent must be passed its own deps.
        info = deps if deps is not None else cast("DepsT", CallInfo(llm=self, purpose=purpose))
        chosen = self.model(model or self.settings.model_extract)
        settings = call.for_model(chosen) if call is not None else None
        try:
            # A fresh call log per run: capabilities given to a run are that run's alone.
            capabilities = [call_log(), self._retry]
            if output_type is None:
                return await agent.run(
                    prompt, model=chosen, deps=info, model_settings=settings, usage_limits=limits, capabilities=capabilities
                )
            return await agent.run(
                prompt,
                output_type=output_type,
                model=chosen,
                deps=info,
                model_settings=settings,
                usage_limits=limits,
                capabilities=capabilities,
            )
        except Exception as e:
            unavailable = as_unavailable(e, model or self.settings.model_extract)
            if unavailable is not None:
                raise unavailable from e
            raise

    async def embed_for_similarity(self, text: str) -> list[float]:
        """Embed one short description, with scoped accounting and bounded transient retries."""
        if self._embedding_model is None:
            if self.settings.model_embedding:
                from personascore.general.backend.llm.direct import direct_embedding  # noqa: PLC0415

                self._embedding_model = direct_embedding(self.settings.model_embedding, self.settings, self._direct_clients)
            elif self.settings.deployment_preset in ("local", "self-hosted"):
                raise ValueError("Set MODEL_EMBEDDING for rubric calibration.")
            else:
                # Vertex's online endpoint for this model takes one text per request.
                self._embedding_provider = google_cloud_provider(self.settings, "us-central1")
                self._embedding_model = GoogleEmbeddingModel(
                    "gemini-embedding-001",
                    provider=self._embedding_provider,
                    settings=GoogleEmbeddingSettings(google_task_type="SEMANTIC_SIMILARITY", dimensions=768),
                )
        model = self._embedding_model
        for attempt in range(3):
            try:
                async with asyncio.timeout(15):
                    result = await model.embed(text, input_type="document")
                if len(result.embeddings) != 1:
                    raise ValueError("Vertex returned an unexpected number of embeddings")
            except (ModelHTTPError, ModelConnectionError, TimeoutError, ValueError) as error:
                await log_embedding(self, model.model_name, error=error)
                # Permanent errors cannot be repaired by waiting; transient errors get bounded backoff.
                retryable = isinstance(error, (ModelConnectionError, TimeoutError)) or (
                    isinstance(error, ModelHTTPError) and (error.status_code == 429 or error.status_code >= 500)
                )
                if not retryable or attempt == 2:
                    raise
                await asyncio.sleep(2**attempt)
            else:
                await log_embedding(self, model.model_name, input_tokens=result.usage.input_tokens)
                return list(result.embeddings[0])
        raise AssertionError("embedding attempts must return or raise")

    async def ping(self) -> str:
        """Smallest possible call, to check the model is reachable before reading any file."""
        result = await self.run(
            _ping,
            "Reply with the single word: ready",
            purpose="ping",
            call=CallSettings(max_tokens=200, effort="low"),
        )
        return result.output.strip()

    async def aclose(self) -> None:
        """Close the Vertex client's connections, on the loop that opened them."""
        # Delete managed caches before closing clients so storage charges stop with the run.
        for (name, _, _), cache in self._grading_caches.items():
            model = self._models.get(name)
            if cache and isinstance(model, GoogleModel):
                try:
                    await model.client.aio.caches.delete(name=cache)
                except APIError as exc:
                    log.info("Managed grading cache for %s will expire (status %s)", name, exc.code)
        self._grading_caches.clear()
        # The SDK clients are owned by this run and must close on the loop that first used them.
        if self._openai is not None:
            await self._openai.close()
        if self._vertex is not None:
            await self._vertex.close()
        if self._embedding_provider is not None:
            await self._embedding_provider.client.aio.aclose()
        await self._direct_clients.aclose()
        self.closed = True


# The fail-fast check's agent: no instructions, plain text back.
_ping: Agent[CallInfo, str] = Agent(name="ping", deps_type=CallInfo)
