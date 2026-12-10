# pyright: strict
"""The model call log: one document per request to the model, in the `llm_calls` collection.

Written after every request by ledger.py, so cost and failures can be traced to a workspace, a project, a job
and a purpose. Nothing in the app reads it back; it is for people investigating usage.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from personascore.general.backend.config import ModelEffort
from personascore.ontology.backend.ids import JobId, ProjectId, WorkspaceId
from personascore.ontology.backend.stored import StoredModel

# Exported so the store's repository and store/validate.py name the collection from one place.
COLLECTION = "llm_calls"


class LlmCall(StoredModel):
    """One request to the model and what it cost. `created_at` is when the response arrived.

    New calls get an `llm_…` id; calls logged before this model existed have MongoDB ObjectIds.
    """

    workspace_id: WorkspaceId | None = Field(default=None, description="The workspace the call is counted against, if any.")
    project_id: ProjectId | None = Field(default=None, description="The project the call was made for, if any.")
    job_id: JobId | None = Field(default=None, description="The job the call was made in, if any.")
    purpose: str = Field(description='What the call was for, in the caller\'s words, e.g. "research role per_1a2b".')
    model: str = Field(description="The model id the request named.")
    criteria_count: int | None = Field(default=None, ge=1, description="Rubric criteria sent in this request.")
    effort: ModelEffort | None = Field(default=None, description="Reasoning level applied to this grading request.")
    delivery: Literal["online", "batch"] | None = Field(default=None, description="Grading request delivery mode.")
    reasoning_tokens: int | None = Field(default=None, ge=0, description="Reasoning tokens included in billed output.")
    input_tokens: int | None = Field(default=None, description="Input tokens billed, as the API reported them.")
    output_tokens: int | None = Field(default=None, description="Output tokens billed, as the API reported them.")
    cache_read_input_tokens: int | None = Field(
        default=None, description="Input tokens read from the prompt cache, when the API reported them."
    )
    stop_reason: str | None = Field(default=None, description='Why the model stopped, e.g. "end_turn" or "max_tokens".')
    request_id: str | None = Field(
        default=None,
        description="The id Vertex gave the request or its response (`msg_vrtx_…` since the Pydantic AI runtime), "
        "for support requests.",
    )
    # Added with the Pydantic AI runtime (llm/runtime.py, llm/ledger.py). Optional, so older rows still load.
    agent: str | None = Field(
        default=None, description='The agent that made the request, e.g. "extract"; none for calls made before agents.'
    )
    cache_write_input_tokens: int | None = Field(
        default=None, description="Input tokens written to the prompt cache, billed above the normal input rate."
    )
    cost_usd: float | None = Field(
        default=None,
        description="Estimated price of the request in US dollars from the genai-prices table; none if the model is "
        "not priced there or the request failed.",
    )
    error_type: str | None = Field(
        default=None,
        description='Why the request failed, as the Pydantic AI exception class, e.g. "ModelOverloadedError"; '
        "none for a request that got an answer.",
    )
    error: str | None = Field(default=None, description="The failure's message, shortened; none for a success.")
    attempts: int | None = Field(
        default=None,
        description="For a failure that outlasted the retries, how many attempts were made in all. A failure that a "
        "later retry recovered from is logged as its own row without this.",
    )
