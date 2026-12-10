"""Test doubles for code that calls the model. Tests never reach Vertex AI (AGENTS.md).

Two kinds, for two kinds of test:

- `FakeVertex` keeps the real Pydantic AI `AnthropicModel` and the real Anthropic SDK and swaps only the network for
  an in-memory `httpx2.MockTransport`. Use it to test what is sent to Vertex and how Vertex's answers and HTTP errors
  are handled: request bodies, error mapping, the call log, token counting.
- `replying`, `scripted` and `unreachable` give an `LlmRun` on Pydantic AI's `FunctionModel`, with no HTTP at all.
  Use them to test an agent's own behaviour: what it does with an answer, which tools it runs.

The conftest sets `pydantic_ai.models.ALLOW_MODEL_REQUESTS = False`, which refuses every non-test model. A
`FakeVertex` lifts that refusal only inside `async with fake.allowed():`, because its transport never leaves the
process.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx2
from anthropic.lib.vertex import AsyncAnthropicVertex
from pydantic import BaseModel
from pydantic_ai import ModelOverloadedError, ModelResponse, TextPart, ToolCallPart, models
from pydantic_ai.capabilities import RetryOnModelErrors
from pydantic_ai.messages import ModelMessage, RetryPromptPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.providers.anthropic import AnthropicProvider

from personascore.general.backend.llm.runtime import ATTEMPTS, LlmRun
from personascore.general.backend.store import Store

# The error `type` Anthropic sends with each HTTP status, so pydantic-ai classifies a fake error as it would a real one
# (it reads the body's type, not only the status: an "overloaded_error" body is an overload whatever the status).
# The Claude model a FakeVertex answers as; the call log records it as the model of every request.
CLAUDE = "claude-opus-5-5"

ERROR_TYPES = {
    400: "invalid_request_error",
    401: "authentication_error",
    403: "permission_error",
    404: "not_found_error",
    413: "request_too_large",
    429: "rate_limit_error",
    500: "api_error",
    529: "overloaded_error",
}


def fast_retry() -> RetryOnModelErrors[Any]:
    """The production retry policy's attempt count, without its waits, so outage tests take milliseconds."""
    return RetryOnModelErrors(max_attempts=ATTEMPTS, initial_delay=0.001, max_delay=0.001)


def message(
    content: Sequence[dict[str, Any]] | str,
    *,
    stop_reason: str = "end_turn",
    input_tokens: int = 10,
    output_tokens: int = 5,
    cache_read: int = 0,
    cache_write: int = 0,
) -> dict[str, Any]:
    """An Anthropic Messages API response body. A string is one text block."""
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else list(content)
    return {
        "id": "msg_fake",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",  # a priced model, so cost estimates work as in production
        "content": blocks,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_read_input_tokens": cache_read,
            "cache_creation_input_tokens": cache_write,
        },
    }


@dataclass
class FakeVertex:
    """Vertex AI in memory: answers each request with the next scripted item and records every request body.

    An item is a response body (see `message`), an HTTP status code answered with Anthropic's error body for that
    status, or a (status, message) pair to choose the error's message. The last item is repeated once the script runs
    out, so `FakeVertex([529])` is a model that never recovers.
    """

    script: list[dict[str, Any] | int | tuple[int, str]]
    bodies: list[dict[str, Any]] = field(default_factory=list)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.bodies.append(json.loads(request.content))
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, (int, tuple)):
            status, text = item if isinstance(item, tuple) else (item, f"fake {item}")
            error = {"type": "error", "error": {"type": ERROR_TYPES[status], "message": text}}
            return httpx2.Response(status, json=error, headers={"request-id": f"req_{status}"})
        if self.bodies[-1].get("stream"):
            # Large `max_tokens` requests are streamed, so they need the answer as server-sent events.
            return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_as_events(item))
        return httpx2.Response(200, json=item, headers={"request-id": "req_ok"})

    def client(self) -> AsyncAnthropicVertex:
        """The Vertex client the app builds, on this fake's transport. A fixed token skips Google sign-in."""
        transport = httpx2.MockTransport(self._handle)
        return AsyncAnthropicVertex(
            project_id="test-project",
            region="global",
            access_token="test-token",
            max_retries=0,
            http_client=httpx2.AsyncClient(transport=transport),
        )

    def llm(
        self,
        store: Store | None = None,
        *,
        workspace_id: str | None = None,
        project_id: str | None = None,
        job_id: str | None = None,
    ) -> LlmRun:
        """An LlmRun that calls this fake as Claude, with the production retry policy minus its waits.

        The model is pinned to Claude whatever the configured default, because this fake speaks Anthropic's API.
        """
        model = AnthropicModel(CLAUDE, provider=AnthropicProvider(anthropic_client=self.client()))
        return LlmRun(
            store, workspace_id=workspace_id, project_id=project_id, job_id=job_id, model=model, retry=fast_retry()
        )

    @asynccontextmanager
    async def allowed(self) -> AsyncIterator[FakeVertex]:
        """Lift the conftest's "no model requests" guard for this fake, whose requests never leave the process."""
        with models.override_allow_model_requests(True):
            yield self


def _as_events(body: dict[str, Any]) -> bytes:
    """A whole response body as the event stream Anthropic sends for a streamed request."""
    start = {**body, "content": [], "stop_reason": None}
    events: list[tuple[str, dict[str, Any]]] = [("message_start", {"type": "message_start", "message": start})]
    for i, block in enumerate(body["content"]):
        if block["type"] == "text":
            first, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": block["text"]}
        else:  # tool_use: the input arrives as JSON text
            first, delta = {**block, "input": {}}, {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        events += [
            ("content_block_start", {"type": "content_block_start", "index": i, "content_block": first}),
            ("content_block_delta", {"type": "content_block_delta", "index": i, "delta": delta}),
            ("content_block_stop", {"type": "content_block_stop", "index": i}),
        ]
    stop = {"stop_reason": body["stop_reason"], "stop_sequence": None}
    events += [
        ("message_delta", {"type": "message_delta", "delta": stop, "usage": body["usage"]}),
        ("message_stop", {"type": "message_stop"}),
    ]
    return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events).encode()


# --------------------------------------------------------------------------- FunctionModel doubles


def _answer(output: BaseModel | str, info: AgentInfo) -> ModelResponse:
    """`output` in the form the agent asked for: an output-tool call, or JSON or plain text."""
    if isinstance(output, str):
        return ModelResponse(parts=[TextPart(output)])
    if info.output_tools:  # tool output mode
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, output.model_dump(mode="json"))])
    return ModelResponse(parts=[TextPart(output.model_dump_json())])  # native or prompted output mode


def replying(*outputs: BaseModel | str, store: Store | None = None) -> tuple[LlmRun, list[list[ModelMessage]]]:
    """An LlmRun whose model gives `outputs` in turn, one per request, and the messages each request carried."""
    pending, seen = list(outputs), []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(list(messages))
        return _answer(pending.pop(0), info)

    return LlmRun(store, model=FunctionModel(respond), retry=fast_retry()), seen


@dataclass
class ToolResult:
    """One tool result the model was sent: which tool, the text it read, and whether it was flagged as an error."""

    tool: str
    text: str
    is_error: bool


@dataclass
class Scripted:
    """A tool loop replayed by `scripted`: the run to pass in, and what each request carried.

    `results[i]` and `prompts[i]` are what request i+1 sent back to the model: the tool results of the turn before, and
    any plain user text (the opening brief, or a note such as an agent's "last turn").
    """

    llm: LlmRun
    results: list[list[ToolResult]] = field(default_factory=list)
    prompts: list[list[str]] = field(default_factory=list)


def scripted(turns: Sequence[Sequence[tuple[str, dict[str, Any]]] | str], *, then: str = "Done.") -> Scripted:
    """A model that replays a tool loop: each turn is a list of (tool name, arguments), or the final text.

    Once the turns run out it answers `then`, ending the loop, so a script can stop by running out.
    """
    pending = list(turns)
    script = Scripted(llm=LlmRun(retry=fast_retry()))

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        last = messages[-1]
        results, prompts = [], []
        for part in getattr(last, "parts", []):
            if isinstance(part, RetryPromptPart):  # a rejection (ModelRetry), as Anthropic's tool_result is_error
                results.append(ToolResult(part.tool_name or "", str(part.content), is_error=True))
            elif isinstance(part, ToolReturnPart):
                failed = part.outcome not in (None, "success")
                results.append(ToolResult(part.tool_name, str(part.content), is_error=failed))
            elif isinstance(part, UserPromptPart) and isinstance(part.content, str):
                prompts.append(part.content)
        script.results.append(results)
        script.prompts.append(prompts)
        turn = pending.pop(0) if pending else then
        if isinstance(turn, str):
            return ModelResponse(parts=[TextPart(turn)])
        return ModelResponse(parts=[ToolCallPart(name, args) for name, args in turn])

    script.llm = LlmRun(model=FunctionModel(respond), retry=fast_retry())
    return script


def unreachable() -> LlmRun:
    """An LlmRun whose model is overloaded on every attempt, which the pipeline must treat as an outage."""

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        raise ModelOverloadedError("claude-test", "overloaded")

    return LlmRun(model=FunctionModel(respond), retry=fast_retry())


def decimal_fields(output: type[BaseModel]) -> list[str]:
    """Where an agent's output schema asks for a decimal number, by JSON path; an agent should ask for none.

    Gemini, which every agent runs on, once wrote a decimal's digits until its answer ran out of tokens
    (scorecards/backend/drafts.py, 2026-12-09). A whole number cannot run on like that, and code does the arithmetic.
    """

    def walk(schema: object, path: str) -> list[str]:
        found: list[str] = []
        if isinstance(schema, dict):
            if schema.get("type") == "number":  # pyright: ignore[reportUnknownMemberType]
                found.append(path or "(root)")
            for key, value in schema.items():  # pyright: ignore[reportUnknownVariableType]
                found += walk(value, f"{path}/{key}")
        elif isinstance(schema, list):
            for i, value in enumerate(schema):  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
                found += walk(value, f"{path}/{i}")
        return found

    return walk(output.model_json_schema(), "")
