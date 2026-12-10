# pyright: strict
"""The call log written from Pydantic AI's hooks: one `llm_calls` row per request to the model, failures included.

Every agent run made through `LlmRun.run` carries this capability, so no agent can forget it. It reads who the call
is for (store, project, run, purpose) from the run's deps, a `CallInfo`.

What a row counts, and why:
- Input tokens are the uncached input, as Anthropic reports and bills them. Pydantic AI's `input_tokens` also adds
  the tokens read from and written to the prompt cache; subtracting them keeps the log and the run stats meaning what
  they meant before the move to Pydantic AI. The cache reads and writes have their own fields.
- Failed attempts get rows too. Pydantic AI's retry capability lists the attempts a request needed before it
  recovered on the response (`failed_attempts`), and each becomes an error row. A request whose retries all fail
  reaches `on_model_request_error` only once, so it is one row carrying the attempt count.
"""

from __future__ import annotations

import warnings
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal, Protocol
from uuid import NAMESPACE_URL, uuid5

from pydantic_ai import ModelRequestContext, ModelResponse, RunContext
from pydantic_ai.capabilities import Hooks

from personascore.general.backend.config import ModelEffort
from personascore.general.backend.llm.calls import LlmCall
from personascore.general.backend.llm.errors import BatchPendingError, BatchRowError
from personascore.ontology.backend import new_id

# Each concurrent slot retains its own durable ID through the agent request and validation retries.
batch_row_id: ContextVar[str] = ContextVar("batch_row_id", default="")


class Account(Protocol):
    """Where a run's calls are logged and counted. `runtime.LlmRun` is the one implementation.

    A protocol rather than LlmRun itself, so this module does not import runtime.py, which imports it.
    """

    record_call: Callable[[LlmCall], Awaitable[None]] | None
    workspace_id: str | None
    project_id: str | None
    job_id: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: float


@dataclass(kw_only=True)
class CallInfo:
    """What every agent run carries in its deps: the run it belongs to and what the call is for.

    The call log reads these. An agent that needs more (a specialist agent needs the project's analysis engine) uses a
    subclass, so the log still finds them.
    """

    llm: Account
    purpose: str
    criteria_count: int | None = None
    effort: ModelEffort | None = None
    delivery: Literal["online", "batch"] | None = None


def call_log() -> Hooks[CallInfo]:
    """A fresh capability that logs every request of the run it is given to."""
    hooks: Hooks[CallInfo] = Hooks()

    @hooks.on.after_model_request
    async def logged(
        ctx: RunContext[CallInfo], *, request_context: ModelRequestContext, response: ModelResponse
    ) -> ModelResponse:
        info, model = ctx.deps, request_context.model.model_name
        # Attempts that failed before this one succeeded, oldest first, so the log reads in the order things happened.
        for attempt in response.failed_attempts or ():
            # The attempt keeps the error only as text, "<ExceptionClass>: <message>".
            kind, _, detail = (attempt.error or "").partition(": ")
            await _write(info, _agent(ctx), model, error_type=kind or None, error=detail[:500] or None)
        usage = response.usage
        cache_read, cache_write = usage.cache_read_tokens or 0, usage.cache_write_tokens or 0
        uncached = (usage.input_tokens or 0) - cache_read - cache_write
        info.llm.input_tokens += uncached
        info.llm.output_tokens += usage.output_tokens or 0
        cost = _cost(response)
        # Unpriced models add nothing; the total is a floor, never an overcount.
        info.llm.cost_usd += cost or 0.0
        await _write(
            info,
            _agent(ctx),
            model,
            batch_row=(response.provider_details or {}).get("batch_row"),
            input_tokens=uncached,
            output_tokens=usage.output_tokens,
            reasoning_tokens=usage.output_reasoning_tokens
            or usage.details.get("reasoning_tokens", usage.details.get("thoughts_tokens")),
            cache_read_input_tokens=cache_read,
            cache_write_input_tokens=cache_write,
            cost_usd=cost,
            # The provider's own stop reason ("end_turn", "tool_use", "max_tokens"), which the old log recorded,
            # rather than pydantic-ai's normalised `finish_reason`.
            stop_reason=(response.provider_details or {}).get("finish_reason") or response.finish_reason,
            request_id=response.provider_response_id,
        )
        return response

    @hooks.on.model_request_error
    async def failed(ctx: RunContext[CallInfo], *, request_context: ModelRequestContext, error: Exception) -> ModelResponse:
        if isinstance(error, BatchPendingError):
            raise error
        await _write(
            ctx.deps,
            _agent(ctx),
            request_context.model.model_name,
            batch_row=error.key if isinstance(error, BatchRowError) else None,
            error_type=type(error).__name__,
            error=str(error)[:500],
            attempts=request_context.attempt,
        )
        raise error  # logging only: the run still fails as it would have

    return hooks


def _agent(ctx: RunContext[Any]) -> str | None:
    """The name of the agent making the request, as the log records it."""
    return getattr(ctx.agent, "name", None)


def _cost(response: ModelResponse) -> float | None:
    """The response's price in dollars, or None for a model genai-prices does not list."""
    try:
        # genai-prices warns about models it cannot price; the log just records None for those.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return float(response.cost().total_price)
    except Exception:  # an unpriced or unnamed model raises; cost is best effort and must never fail a run
        return None


async def log_embedding(
    llm: Account, model: str, *, input_tokens: int | None = None, error: Exception | None = None
) -> None:
    """Record an embedding request in the same ledger as generative requests."""
    info = CallInfo(llm=llm, purpose="scorecard_anchor_embedding")
    if error is not None:
        await _write(info, None, model, error_type=type(error).__name__, error=str(error)[:500])
    else:
        llm.input_tokens += input_tokens or 0
        await _write(info, None, model, input_tokens=input_tokens)


async def _write(info: CallInfo, agent: str | None, model: str, **fields: str | float | None) -> None:
    """Append one row, if the run has a store (scripts and evals may run without one)."""
    llm = info.llm
    if llm.record_call is None:
        return
    # Validated rather than constructed, so the loosely typed `fields` are checked against the model's own types.
    batch_row = fields.pop("batch_row", None)
    call_id = f"llm_{uuid5(NAMESPACE_URL, f'{llm.job_id}/{batch_row}').hex}" if batch_row else new_id("llm")
    call = LlmCall.model_validate(
        {
            "id": call_id,
            "workspace_id": llm.workspace_id,
            "project_id": llm.project_id,
            "job_id": llm.job_id,
            "purpose": info.purpose,
            "criteria_count": info.criteria_count,
            "effort": info.effort,
            "delivery": info.delivery,
            "agent": agent,
            "model": model,
            **fields,
        }
    )
    await llm.record_call(call)
