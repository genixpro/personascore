# pyright: strict
"""The API's shared response shapes: the base of every response, the start-up config and a job's progress.

Each module declares its own request and response models beside its routes (for example
`personascore/workspace/backend/schemas.py`); this file holds only what belongs to no module. The web app's types are
generated from these models through the OpenAPI schema (`pscore generate api-types`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from personascore.general.backend.store.jobs import Job
from personascore.ontology.backend.enums import JobState
from personascore.ontology.backend.ids import JobId


def additive_response_fields(schema: dict[str, Any]) -> None:
    """Keep additive fields optional for clients that also consume older server responses."""
    properties: dict[str, dict[str, Any]] = schema.get("properties", {})
    optional = {name for name, prop in properties.items() if prop.pop("x-response-optional", False)}
    schema["required"] = [field for field in schema.get("required", []) if field not in optional]


def optional_response_fields(schema: dict[str, Any]) -> None:
    """Addresses can be absent on older resources."""
    additive_response_fields(schema)
    schema["required"] = [field for field in schema["required"] if not field.endswith("url_segment")]


class Out(BaseModel):
    """A response shape.

    Every field is always sent, so the generated TypeScript types mark fields with defaults as present rather than
    optional (see personascore.general.backend.api.typescript).
    """

    # Pydantic marks a field with a default as required in the *serialization* schema when this is set, which is
    # the truth for responses: the field is always in the JSON, even if only with its default.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True, json_schema_extra=additive_response_fields)


class AddressedOut(Out):
    """A browser resource with its canonical route component."""

    model_config = ConfigDict(json_schema_extra=optional_response_fields)

    id: str = Field(description="Resource identity for app requests.")
    url_segment: str | None = Field(default=None, description="Canonical browser URL component.")


class FirebaseConfig(Out):
    """The Firebase web config the browser signs in with. Public by design (config.py)."""

    api_key: str = Field(description="Firebase web API key.")
    auth_domain: str = Field(description="Firebase Auth domain the sign-in pop-up opens on.")
    project_id: str = Field(description="Firebase project id.")
    app_id: str = Field(description="Firebase web app id.")


class ConfigOut(Out):
    """GET /api/config: what the web app needs before sign-in. Needs no token."""

    model_config = ConfigDict(json_schema_extra=optional_response_fields)

    auth_mode: str = Field(
        default="firebase", description="Human sign-in method.", json_schema_extra={"x-response-optional": True}
    )
    billing_mode: str = Field(
        default="prepaid", description="Workspace credit policy.", json_schema_extra={"x-response-optional": True}
    )
    features: dict[str, bool] = Field(
        default_factory=dict,
        description="Model tasks enabled by the installation.",
        json_schema_extra={"x-response-optional": True},
    )
    firebase: FirebaseConfig = Field(description="Firebase web config to sign in with.")
    document_scoring: bool = Field(
        default=False, description="Native document intake is configured.", json_schema_extra={"x-response-optional": True}
    )
    agent_session: bool = Field(
        default=False,
        description="This browser has a delegated Persona Score session cookie.",
        json_schema_extra={"x-response-optional": True},
    )
    auth_dev_user: str | None = Field(
        default=None,
        description="Local development only: when set, skip sign-in entirely and act as this email address.",
    )
    events_origin: str | None = Field(
        default=None,
        description="Origin the browser opens the live event stream on; None means this same address. Set in the "
        "cloud because Firebase Hosting holds streamed responses back until they end.",
    )


class JobOut(Out):
    """How far a piece of long-running work has got."""

    id: JobId = Field(description="The job's id.")
    state: JobState = Field(description="Where it stands. `done` and `failed` are final.")
    stage: str = Field(description='What it is doing now, in words to show: "Capturing the page". Empty when idle.')
    done: int = Field(description="How many of its steps have finished.")
    total: int = Field(description="How many steps it has in all.")
    error: str | None = Field(default=None, description="Why it failed, in plain language; null unless it did.")
    cost_usd: float = Field(description="The estimated price of the model calls it has made so far.")
    started_at: datetime | None = Field(default=None, description="When work began (UTC); null while queued.")
    finished_at: datetime | None = Field(default=None, description="When it ended, done or failed (UTC).")


def job_out(job: Job) -> JobOut:
    """A stored job as the API sends it."""
    return JobOut(
        id=job.id,
        state=job.state,
        stage=job.stage,
        done=job.done,
        total=job.total,
        error=job.error,
        cost_usd=job.cost_usd,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )
