"""The call log: one `llm_calls` row per request to the model, failures included.

These run the real Anthropic model class over `FakeVertex`, so the numbers and ids come from Vertex-shaped answers.
"""

from __future__ import annotations

import pytest
from pydantic_ai import Agent

from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.llm.llm_testing import CLAUDE, FakeVertex, message
from personascore.general.backend.llm.runtime import ATTEMPTS
from personascore.general.backend.store import Store

# Tests here are at different levels, so each carries its own level (test-tags.toml).
# The model is faked at Vertex; the tests that log to a real store are component and need mongo.

# Agents carry the name the log records; instructions-only, so every answer is plain text.
helper = Agent(name="helper", instructions="Answer briefly.")


@pytest.mark.component
@pytest.mark.record_store
async def test_a_successful_request_is_logged_with_its_usage_and_ids(store: Store):
    """The row names the project, run, purpose and agent, and counts tokens as Anthropic bills them."""
    fake = FakeVertex([message("ok", input_tokens=10, output_tokens=5, cache_read=100, cache_write=7)])
    llm = fake.llm(store, project_id="proj_1", job_id="job_1")
    async with fake.allowed():
        await llm.run(helper, "hello", purpose="extract:CIM.pdf")
    [row] = await store.llm_calls.for_job("job_1")
    expected = {
        "project_id": "proj_1",
        "purpose": "extract:CIM.pdf",
        "agent": "helper",
        "input_tokens": 10,  # uncached input only, as Anthropic reports it; pydantic-ai's own count adds the cache
        "output_tokens": 5,
        "cache_read_input_tokens": 100,
        "cache_write_input_tokens": 7,
        "stop_reason": "end_turn",
        "request_id": "msg_fake",
        "error_type": None,
    }
    got = {k: getattr(row, k) for k in expected}
    assert got == expected, f"expected the logged call to read {expected}, got {got}"
    assert row.model == CLAUDE, f"expected the model the fake answers as, {CLAUDE!r}, got {row.model!r}"


@pytest.mark.component
@pytest.mark.record_store
async def test_attempts_that_failed_before_a_retry_succeeded_are_logged_too(store: Store):
    """Two overloaded attempts and a success make three rows, so failures show up in the log."""
    fake = FakeVertex([529, 429, message("ok")])
    async with fake.allowed():
        await fake.llm(store, job_id="job_1").run(helper, "hello", purpose="split:a.pdf")
    rows = await store.llm_calls.for_job("job_1")
    got = [r.error_type for r in rows]
    assert got == ["ModelOverloadedError", "ModelRateLimitError", None], f"expected two failures then a success, got {got}"
    assert all(r.purpose == "split:a.pdf" for r in rows), "every attempt must carry the request's purpose"


@pytest.mark.component
@pytest.mark.record_store
async def test_a_request_that_never_succeeds_is_logged_once_with_its_attempt_count(store: Store):
    """When every retry fails, pydantic-ai reports the request once; the row says how many attempts it took."""
    fake = FakeVertex([529])
    llm = fake.llm(store, job_id="job_1")
    async with fake.allowed():
        with pytest.raises(ModelUnavailable):
            await llm.run(helper, "hello", purpose="ping")
    rows = await store.llm_calls.for_job("job_1")
    got = [(r.error_type, r.attempts) for r in rows]
    assert got == [("ModelOverloadedError", ATTEMPTS)], f"expected one failed row after {ATTEMPTS} attempts, got {got}"
    assert len(fake.bodies) == ATTEMPTS, f"expected {ATTEMPTS} HTTP attempts, saw {len(fake.bodies)}"


@pytest.mark.unit
async def test_without_a_store_nothing_is_logged_but_tokens_still_add_up():
    """Scripts and evals run without a store; the run's token totals must still be right."""
    fake = FakeVertex([message("ok", input_tokens=10, output_tokens=5, cache_read=100)])
    llm = fake.llm()
    async with fake.allowed():
        await llm.run(helper, "hello", purpose="ping")
        await llm.run(helper, "again", purpose="ping")
    totals = (llm.input_tokens, llm.output_tokens)
    assert totals == (20, 10), f"expected uncached input and output summed over both calls, got {totals}"


@pytest.mark.unit
async def test_the_run_adds_up_the_cost_of_its_calls():
    """Evals report what a case cost; the run sums each priced response's estimate."""
    fake = FakeVertex([message("ok", input_tokens=1000, output_tokens=1000)])
    # fake.llm() pins the model to Claude: the default is Gemini, which this fake does not answer, so a bare
    # LlmRun(vertex=...) would call the real Gemini endpoint.
    llm = fake.llm()
    async with fake.allowed():
        await llm.run(helper, "hello", purpose="ping")
        await llm.run(helper, "again", purpose="ping")
    assert llm.cost_usd > 0, f"expected a positive cost for a priced model, got {llm.cost_usd}"
