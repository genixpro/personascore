"""LlmRun: one run's access to the model.

Agents get their model from the run, outages surface as `ModelUnavailable`, and tests can never reach Vertex.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from google.genai.errors import ClientError
from google.genai.types import CachedContent
from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelRequestRejectedError, NativeOutput, models
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import OpenAIResponsesModel

from personascore.general.backend.config import Settings
from personascore.general.backend.llm import runtime
from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.llm.gemini import gemini_model
from personascore.general.backend.llm.llm_testing import FakeVertex, message, replying, unreachable
from personascore.general.backend.llm.runtime import CallSettings, LlmRun

# LlmRun with the model faked at Vertex (FakeVertex): no store, no network (test-tags.toml).
pytestmark = pytest.mark.unit


class Verdict(BaseModel):
    """A tiny structured answer for these tests."""

    same: bool = Field(description="Whether the two names are the same entity.")


judge = Agent(name="judge", output_type=NativeOutput(Verdict), instructions="Decide.")


def test_the_test_suite_refuses_real_model_requests():
    """The conftest turns pydantic-ai's guard on, so a test that forgets a fake fails instead of calling Vertex."""
    assert models.ALLOW_MODEL_REQUESTS is False, "conftest must set pydantic_ai.models.ALLOW_MODEL_REQUESTS = False"


async def test_a_real_model_is_refused_under_test(monkeypatch):
    """The production LlmRun, unfaked, raises before any request is sent."""
    llm = LlmRun()
    monkeypatch.setattr(llm.settings, "gcp_project", "test-project")
    with pytest.raises(RuntimeError, match="ALLOW_MODEL_REQUESTS"):
        await llm.run(judge, "a vs b", purpose="test")


async def test_an_agent_built_without_a_model_gets_the_runs_model():
    """Agents are module-level and modelless; the run supplies the model, here a FunctionModel."""
    llm, _ = replying(Verdict(same=True))
    result = await llm.run(judge, "a vs b", purpose="test")
    assert result.output == Verdict(same=True), f"expected the scripted verdict, got {result.output!r}"


async def test_settings_reach_vertex_as_the_request_names_them():
    """Effort and the output limit go into the request body that Vertex receives."""
    fake = FakeVertex([message('{"same": false}')])
    async with fake.allowed():
        await fake.llm().run(judge, "a vs b", purpose="test", call=CallSettings(max_tokens=800, effort="low"))
    body = fake.bodies[0]
    got = (body["max_tokens"], body["output_config"]["effort"], body["output_config"]["format"]["type"])
    assert got == (800, "low", "json_schema"), f"expected max_tokens, effort and native output in the request, got {got}"


async def test_an_outage_raises_model_unavailable_after_the_retries():
    """An overloaded model is retried, then reported as the outage the pipeline backs off from."""
    with pytest.raises(ModelUnavailable):
        await unreachable().run(judge, "a vs b", purpose="test")


async def test_a_rejected_request_is_not_an_outage():
    """A 400 is about this request; it propagates as itself so the pipeline blames only this file."""
    fake = FakeVertex([400])
    async with fake.allowed():
        # Its own class, not ModelUnavailable (which is not a subclass of it), so the pipeline blames only this file.
        with pytest.raises(ModelRequestRejectedError):
            await fake.llm().run(judge, "a vs b", purpose="test")
    assert len(fake.bodies) == 1, f"a rejected request must not be retried, saw {len(fake.bodies)} attempts"


async def test_ping_asks_for_one_word_and_returns_it():
    """The pipeline's fail-fast check, as before: a tiny low-effort request."""
    fake = FakeVertex([message("ready")])
    async with fake.allowed():
        answer = await fake.llm().ping()
    assert answer == "ready", f"expected the model's word back, got {answer!r}"
    got = (fake.bodies[0]["max_tokens"], fake.bodies[0]["output_config"]["effort"])
    assert got == (200, "low"), f"expected a 200-token low-effort ping, got {got}"


async def test_closing_a_run_closes_its_vertex_client():
    """The worker and the API each close the run's HTTP client on the event loop that opened it."""
    fake = FakeVertex([message("ready")])
    llm = fake.llm()
    async with fake.allowed():
        await llm.ping()
    await llm.aclose()
    assert llm.closed, "aclose must close the Vertex client"


def test_call_settings_become_claude_settings_unchanged():
    """On Claude, effort and each cache flag map onto Anthropic's own settings, and unset flags are not sent."""
    claude = FakeVertex([]).llm().model("unused")
    assert isinstance(claude, AnthropicModel)
    got = CallSettings(max_tokens=800, effort="low", cache_instructions=True).for_model(claude)
    assert got == {"max_tokens": 800, "anthropic_effort": "low", "anthropic_cache_instructions": True}, f"got {got}"


def test_call_settings_become_gemini_thinking_levels():
    """On Gemini, effort is the thinking level; Claude's levels above "high" map onto Gemini's highest."""
    model = gemini_model("gemini-3.8-flash", Settings(gcp_project="test-project", vertex_access_token="test-token"))
    assert isinstance(model, GoogleModel)
    assert CallSettings(max_tokens=900, effort="medium", cache_instructions=True).for_model(model) == {
        "max_tokens": 900,
        "thinking": "medium",
    }
    assert CallSettings(max_tokens=900, effort="max").for_model(model)["thinking"] == "high"  # pyright: ignore[reportTypedDictNotRequiredAccess]


def test_a_gemini_model_name_selects_gemini_and_a_claude_name_selects_claude(monkeypatch):
    """The provider follows the model id, so changing MODEL_EXTRACT is all it takes to switch."""
    llm = LlmRun()
    monkeypatch.setattr(llm.settings, "gcp_project", "test-project")
    monkeypatch.setattr(llm.settings, "vertex_access_token", "test-token")
    assert isinstance(llm.model("gemini-3.8-flash"), GoogleModel)
    assert isinstance(llm.model("claude-opus-5-5"), AnthropicModel)


async def test_grading_cache_reuses_the_pdf_and_falls_back_for_an_ineligible_capture(monkeypatch):
    name = "gemini-3.1-flash-lite"
    model = gemini_model(name, Settings(gcp_project="test-project", vertex_access_token="test-token"))
    caches = model.client.aio.caches
    create = AsyncMock(
        side_effect=[
            CachedContent(name="projects/test-project/locations/global/cachedContents/pdf"),
            ClientError(400, {"error": {"message": "Capture below minimum cache size"}}),
        ]
    )
    delete = AsyncMock()
    monkeypatch.setattr(caches, "create", create)
    monkeypatch.setattr(caches, "delete", delete)
    monkeypatch.setattr(runtime, "gemini_model", lambda *_: model)
    llm = LlmRun()
    cache = await llm.grading_document_cache(name, b"capture", "Grade the capture.")
    assert await llm.grading_document_cache(name, b"capture", "Grade the capture.") == cache
    assert (
        CallSettings(max_tokens=100, effort="medium", cached_content=cache).for_model(model).get("google_cached_content")
        == cache
    )
    assert await llm.grading_document_cache(name, b"shorter", "Grade the capture.") is None
    assert await llm.grading_document_cache(name, b"shorter", "Grade the capture.") is None
    assert create.await_count == 2
    await llm.aclose()
    delete.assert_awaited_once_with(name=cache)


async def test_openai_models_share_the_client_closed_with_the_run(monkeypatch):
    llm = LlmRun()
    monkeypatch.setattr(llm.settings, "openai_api_key", "offline")
    first = llm.model("gpt-6-luna")
    second = llm.model("gpt-6-sol")
    assert isinstance(first, OpenAIResponsesModel) and isinstance(second, OpenAIResponsesModel)
    await llm.aclose()
    assert first.client is second.client and first.client.is_closed()


@pytest.mark.parametrize(
    ("route", "system"),
    [
        ("openai:judge", "openai"),
        ("anthropic:judge", "anthropic"),
        ("gemini:judge", "google"),
        ("compatible:judge", "openai"),
    ],
)
async def test_direct_model_routes_without_a_google_cloud_project(monkeypatch, route, system):
    settings = Settings(
        openai_api_key="openai-test",
        anthropic_api_key="anthropic-test",
        gemini_api_key="gemini-test",
        compatible_base_url="http://localhost:11434/v1",
    )
    monkeypatch.setattr(runtime, "get_settings", lambda: settings)
    run = LlmRun()
    try:
        model = run.model(route)
        assert model.model_name == "judge"
        assert model.system == system
        assert run.model(route) is model
    finally:
        await run.aclose()


async def test_compatible_endpoint_requires_an_explicit_address(monkeypatch):
    monkeypatch.setattr(runtime, "get_settings", lambda: Settings.model_validate({}))
    with pytest.raises(ValueError, match="COMPATIBLE_BASE_URL"):
        LlmRun().model("compatible:local-judge")


async def test_direct_embedding_does_not_require_vertex(monkeypatch):
    from pydantic_ai.embeddings.openai import OpenAIEmbeddingModel

    settings = Settings(deployment_preset="local", openai_api_key="offline")
    monkeypatch.setattr(runtime, "get_settings", lambda: settings)
    embed = AsyncMock()
    embed.return_value.embeddings = [[0.1, 0.2]]
    embed.return_value.usage.input_tokens = 1
    monkeypatch.setattr(OpenAIEmbeddingModel, "embed", embed)
    run = LlmRun()
    try:
        assert await run.embed_for_similarity("anchor") == [0.1, 0.2]
    finally:
        await run.aclose()


def test_self_hosted_preflight_uses_the_selected_tier_and_embedding_adapter():
    from personascore.general.backend.llm.features import feature_issues

    settings = Settings(
        deployment_preset="local",
        model_analysis="openai:example",
        openai_api_key="offline",
        model_embedding="anthropic:unsupported",
    )
    issues = feature_issues(settings)
    assert issues["scoring"] is None
    assert issues["research"] and "MODEL_ANALYSIS" in issues["research"]
    assert issues["calibration"] and "MODEL_EMBEDDING" in issues["calibration"]


async def test_compatible_gpt_model_uses_only_chat_settings(monkeypatch):
    monkeypatch.setattr(runtime, "get_settings", lambda: Settings(compatible_base_url="http://localhost"))
    run = LlmRun()
    try:
        call = CallSettings(max_tokens=800, effort="low", cache_document=True)
        assert call.for_model(run.model("compatible:gpt-example")) == {"max_tokens": 800}
    finally:
        await run.aclose()
