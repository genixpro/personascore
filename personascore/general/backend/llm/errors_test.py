"""Which model failures count as an outage: the pipeline backs off from those and blames no file for them."""

from __future__ import annotations

import pytest
from google.auth.exceptions import RefreshError
from pydantic_ai import (
    ModelAuthenticationError,
    ModelConnectionError,
    ModelNotFoundError,
    ModelOverloadedError,
    ModelQuotaExceededError,
    ModelRateLimitError,
    ModelRequestRejectedError,
    ModelServerError,
    ModelTimeoutError,
    ModelUnavailableError,
    OutputTokenLimitExceeded,
    UnexpectedModelBehavior,
)

from personascore.general.backend.llm.errors import ModelUnavailable, as_unavailable

# Error classification over constructed exceptions (test-tags.toml).
pytestmark = pytest.mark.unit

MODEL = "claude-test"


@pytest.mark.parametrize(
    "error",
    [
        ModelRateLimitError(MODEL, "failed"),
        ModelOverloadedError(MODEL, "failed"),
        ModelUnavailableError(MODEL, "failed"),
        ModelServerError(MODEL, "failed"),
        ModelConnectionError(MODEL, "failed"),
        ModelTimeoutError(MODEL, "failed"),
        ModelAuthenticationError(MODEL, "failed"),
        ModelNotFoundError(MODEL, "failed"),
        ModelQuotaExceededError(MODEL, "failed"),
        RefreshError("no credentials"),
    ],
    ids=lambda e: type(e).__name__,
)
def test_failures_waiting_or_setup_can_fix_are_an_outage(error: Exception):
    """Unreachable, overloaded, unauthorised or not-enabled models are outages."""
    mapped = as_unavailable(error)
    assert isinstance(mapped, ModelUnavailable), f"expected {type(error).__name__} to be an outage, got {mapped!r}"


@pytest.mark.parametrize(
    "error",
    [
        ModelRequestRejectedError(MODEL, "failed"),
        OutputTokenLimitExceeded("cut off"),
        UnexpectedModelBehavior("invalid output"),
        ValueError("anything else"),
    ],
    ids=lambda e: type(e).__name__,
)
def test_failures_of_one_request_are_not_an_outage(error: Exception):
    """A rejected request or a bad answer is about the file being read, so it stays that file's failure."""
    assert as_unavailable(error) is None, f"expected {type(error).__name__} to stay a per-file failure"


def test_a_model_that_is_not_enabled_says_where_to_enable_it():
    """The not-found message names Model Garden, the fix an operator needs (README, Deploy)."""
    mapped = as_unavailable(ModelNotFoundError(MODEL, "failed"))
    assert mapped is not None and "Model Garden" in str(mapped), f"expected a Model Garden hint, got {mapped}"


def test_direct_authentication_error_identifies_the_selected_provider():
    mapped = as_unavailable(ModelAuthenticationError(MODEL, "failed"), "anthropic:judge")
    assert mapped and "anthropic" in str(mapped) and "Vertex" not in str(mapped)
