# pyright: strict
"""Run a single-turn grading agent against its provider's durable Batch rows.

Pydantic AI prepares each grading request and validates the response. Each provider uses its own job backend,
so only the wire request and response cross the batch boundary. A pending row suspends the card until a later
worker delivery. Each card replays the same identified sampling slots.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING, cast

from anthropic import Omit
from google.genai import _common
from google.genai.models import _GenerateContentParameters_to_vertex  # pyright: ignore[reportPrivateUsage]  # Pinned Vertex wire serializer.
from pydantic import AliasChoices, BaseModel, Field, JsonValue
from pydantic_ai import InlineDefsJsonSchemaTransformer
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
from pydantic_ai.models.batch import BatchRequest, BatchResult
from pydantic_ai.models.google import GoogleModel, GoogleModelSettings
from pydantic_ai.models.wrapper import WrapperModel

from personascore.general.backend.llm.errors import BatchPendingError, BatchRowError
from personascore.general.backend.llm.ledger import batch_row_id

if TYPE_CHECKING:
    from pydantic_ai.messages import ModelMessage, ModelResponse
    from pydantic_ai.models import ModelRequestParameters
    from pydantic_ai.settings import ModelSettings


class BatchRow(BaseModel):
    """A Vertex result without its echoed request, which can contain a multi-megabyte PDF."""

    custom_id: str = Field(
        validation_alias=AliasChoices("custom_id", "key"), description="Stable card, model, slot and attempt."
    )
    response: dict[str, JsonValue] = Field(default_factory=dict, description="Native provider response body.")
    status: str | None = Field(default=None, description="Provider error when a row did not complete.")


class GradingBatchModel(WrapperModel):
    """Capture each agent request for submission or replay its immutable result through its own SDK."""

    def __init__(self, model: Model, results: dict[str, BatchRow]) -> None:
        super().__init__(model)
        self.results = results
        self.requests: dict[str, str] = {}

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        """Decode a completed request exactly once per replay, or add its body to the next batch."""
        key = batch_row_id.get()
        if not key:
            raise ValueError("Batch grading requires an identified sampling slot")
        request = BatchRequest(
            custom_id=key,
            messages=messages,
            model_settings=model_settings,
            model_request_parameters=model_request_parameters,
        )
        result = self.results.get(key)
        if result is None:
            self.requests[key] = await self._encode(request)
            raise BatchPendingError
        # Successful replays enter the same output validation, token accounting and trace hooks as a new call.
        if result.status or not result.response:
            raise BatchRowError(key, result.status or "missing response")
        data = (
            {"type": "succeeded", "message": result.response}
            if isinstance(self.wrapped, AnthropicModel)
            else result.response
        )
        response = self.wrapped.batch_decode(BatchResult(custom_id=key, status="succeeded", body=json.dumps(data)), request)
        response.provider_details = {**(response.provider_details or {}), "batch_row": key}
        return response

    async def _encode(self, request: BatchRequest) -> str:
        """Use the provider serializer corresponding to the immutable judge."""
        model = self.wrapped
        if isinstance(model, AnthropicModel):
            return await _claude_body(model, request)
        if isinstance(model, GoogleModel):
            settings, params = model.prepare_request(request.model_settings, request.model_request_parameters)
            # Vertex imports JSONL through BigQuery, whose column names cannot contain $defs or $ref.
            params = replace(
                params,
                output_tools=[
                    replace(tool, parameters_json_schema=InlineDefsJsonSchemaTransformer(tool.parameters_json_schema).walk())
                    for tool in params.output_tools
                ],
            )
            contents, config = await model._build_content_and_config(  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]  # Pinned SDK codec.
                request.messages, cast("GoogleModelSettings", settings or {}), params
            )
            # Vertex's Batch input is the ordinary generateContent REST body without the online endpoint.
            body = _GenerateContentParameters_to_vertex(
                model.client._api_client,  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]  # Pinned SDK codec.
                {"contents": contents, "config": config},
            )
            return json.dumps(_common.encode_unserializable_types(_common.convert_to_dict(body)))
        return (await model.batch_encode(request)).body


async def _claude_body(model: AnthropicModel, request: BatchRequest) -> str:
    """The pinned Vertex serializer; Pydantic AI's Anthropic batch encoder uses direct API credentials."""
    prepared_settings, parameters = model.prepare_request(request.model_settings, request.model_request_parameters)
    messages = request.messages
    claude = cast("AnthropicModelSettings", prepared_settings or {})
    prepared = await model._prepare_messages_create(messages, claude, parameters)  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]  # Pinned SDK codec.
    params = model._messages_create_params(  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]  # Pinned SDK codec.
        messages, claude, prepared, prepared.container, prepared.initial_thinking, prepared.initial_thinking_override
    )
    body = {k: v for k, v in params.items() if k not in ("model", "extra_body") and not isinstance(v, Omit)}
    extra = params.get("extra_body")
    if isinstance(extra, dict):
        body.update(cast("dict[str, object]", extra))
    body["anthropic_version"] = "vertex-2023-10-16"
    if prepared.initial_betas:
        body["anthropic_beta"] = sorted(prepared.initial_betas)
    return json.dumps(body, separators=(",", ":"))
