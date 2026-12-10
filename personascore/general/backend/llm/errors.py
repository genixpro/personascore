# pyright: strict
"""Model failures the pipeline treats as an outage rather than as a problem with the file being read.

An outage (the model is overloaded, unreachable, not enabled, or we have no credentials) makes a pass back off and
try again later, and counts nothing against the files it was reading. Every other failure (a rejected request, a cut
off or invalid answer) belongs to the one request that hit it and propagates as itself.
"""

from __future__ import annotations

from google.auth.exceptions import GoogleAuthError
from pydantic_ai import (
    ModelAuthenticationError,
    ModelConnectionError,
    ModelNotFoundError,
    ModelQuotaExceededError,
    ModelRateLimitError,
    ModelServerError,
    ModelUnavailableError,
    UnexpectedModelBehavior,
)

from personascore.general.backend.config import get_settings


class BatchPendingError(Exception):
    """The agent is waiting for a named row in a provider batch."""


class BatchRowError(UnexpectedModelBehavior):
    """A failed provider row retains its identity when a later worker replays it."""

    def __init__(self, key: str, detail: str) -> None:
        super().__init__(f"Batch row {key} failed: {detail[:300]}")
        self.key = key


class ModelUnavailable(RuntimeError):  # noqa: N818  # the pipeline's established name for an outage
    """The model could not be reached (not enabled for the project, no quota, no credentials, or down)."""


# Failures that waiting or fixing the project's setup will cure. ModelUnavailableError covers an overloaded model
# (529) and ModelConnectionError a timeout. Rate limits and server errors are retried first (runtime.py), so reaching
# here means they outlasted the retries, so they count as an outage.
_TRANSIENT = (ModelRateLimitError, ModelUnavailableError, ModelServerError, ModelConnectionError, ModelQuotaExceededError)


def as_unavailable(error: BaseException, route: str = "") -> ModelUnavailable | None:
    """The outage `error` amounts to, with a message saying what to do, or None if it is not an outage."""
    provider, qualified, _ = route.partition(":")
    if qualified and isinstance(error, (ModelAuthenticationError, ModelNotFoundError, *_TRANSIENT)):
        return ModelUnavailable(f"Check {provider} model access for {route} ({type(error).__name__}).")
    settings = get_settings()
    # Checked most specific first: authentication and not-found errors are subclasses of a rejected request, which
    # is otherwise not an outage, so they must be matched before anything broader could claim them.
    if isinstance(error, ModelNotFoundError):
        return ModelUnavailable(
            f"Claude model not available in project {settings.gcp_project!r} (region {settings.vertex_region!r}). "
            f"Enable it in Vertex AI Model Garden. Detail: {error}"
        )
    if isinstance(error, ModelAuthenticationError):  # Vertex answers 401 and 403 (no permission) with this
        return ModelUnavailable(f"No permission to call the model on Vertex AI: {error}")
    if isinstance(error, GoogleAuthError):  # raised before any request, when Google credentials can't be loaded
        return ModelUnavailable(f"No Google Cloud credentials for calling the model: {str(error)[:300]}")
    if isinstance(error, _TRANSIENT):
        return ModelUnavailable(f"The model could not be reached: {str(error)[:300]}")
    return None
