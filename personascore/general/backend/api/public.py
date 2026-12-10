# pyright: strict
"""The customer API reference and the shared job and quote endpoints."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from personascore.general.backend.api.public_contract import (
    ERROR_RESPONSES,
    PublicRoute,
    RetryId,
    once,
    require,
    resolve_scorecard_ids,
)
from personascore.general.backend.api.schemas import JobOut, job_out
from personascore.general.backend.billing import routes as billing
from personascore.general.backend.billing.routes import QuoteOut, quote
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import target
from personascore.general.backend.store.score_runs import MAX_RUN_CARDS
from personascore.general.backend.store.wallet import Tier
from personascore.general.backend.tenancy.api_keys import key_project
from personascore.general.backend.tenancy.auth import get_store
from personascore.ontology.backend.sids import ScorecardRevisionSid, SidKind


class QuoteRequest(BaseModel):
    """Selected action and target; prices always come from the server."""

    action: Literal["score", "research"] = Field(description="Operation being priced.")
    subject: str | None = Field(default=None, max_length=2000, description="URL or persona id.")
    tier: Tier = Field(default="standard", description="Grading tier.")
    scorecard_ids: list[ScorecardRevisionSid] = Field(
        default_factory=list, max_length=MAX_RUN_CARDS, description="Scorecard revisions to quote."
    )


router = APIRouter(
    prefix="/api/v1/projects/{project_id}", tags=["Jobs and quotes"], responses=ERROR_RESPONSES, route_class=PublicRoute
)


@router.get("/jobs/{job_id}", operation_id="get_job", dependencies=[Depends(require("read"))])
async def get_job(job_id: str, project: Project = Depends(key_project), store: Store = Depends(get_store)) -> JobOut:
    """Poll progress until done or failed. Requires read permission."""
    job = await store.jobs.get(project.scope, job_id)
    if job is None:
        raise HTTPException(404, "Job not found.")
    return job_out(job)


@router.post("/quotes", operation_id="create_quote", status_code=201)
async def create_quote(
    *,
    body: QuoteRequest,
    request: Request,
    request_id: RetryId,
    project: Project = Depends(key_project),
    key: KeyInfo = Depends(require("run")),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> QuoteOut:
    """Quote research or scoring in a billing-enabled workspace. Requires run permission."""
    if body.action == "research" and body.subject:
        subject = await target(store, project.scope, SidKind.persona, body.subject)
        if subject is None:
            raise HTTPException(404, "Persona not found.")
        body = body.model_copy(update={"subject": subject})
    values = body.model_dump(exclude={"scorecard_ids"})
    internal = await resolve_scorecard_ids(store, project.scope, body.scorecard_ids) if body.action == "score" else []
    request_body = billing.QuoteRequest(**values, scorecard_ids=internal)
    return await once(
        store,
        key,
        request,
        request_id,
        QuoteOut,
        start=lambda: quote(request_body, project, settings, store),
    )
