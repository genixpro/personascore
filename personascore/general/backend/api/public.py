# pyright: strict
"""The customer API reference and the shared job and quote endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from personascore.general.backend.api.public_contract import (
    ERROR_RESPONSES,
    PublicRoute,
    RetryId,
    once,
    require,
    resolve_scorecard_revision_ids,
)
from personascore.general.backend.api.schemas import JobOut, job_out
from personascore.general.backend.billing import routes as billing
from personascore.general.backend.billing.routes import PersonaResearchPricingTarget, QuoteOut, quote
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import target
from personascore.general.backend.store.score_runs import MAX_RUN_CARDS
from personascore.general.backend.tenancy.api_keys import key_project
from personascore.general.backend.tenancy.auth import get_store
from personascore.ontology.backend.sids import ScorecardRevisionSid, SidKind


class PublicQuoteRequest(billing.QuoteRequest):
    """Price a selected target using Persona Score public identifiers."""

    scorecard_revision_ids: list[ScorecardRevisionSid] = Field(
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
    body: PublicQuoteRequest,
    request: Request,
    request_id: RetryId,
    project: Project = Depends(key_project),
    key: KeyInfo = Depends(require("run")),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> QuoteOut:
    """Quote research or scoring in a billing-enabled workspace. Requires run permission."""
    pricing_target = body.pricing_target
    if isinstance(pricing_target, PersonaResearchPricingTarget) and pricing_target.persona_id:
        persona_id = await target(store, project.scope, SidKind.persona, pricing_target.persona_id)
        if persona_id is None:
            raise HTTPException(404, "Persona not found.")
        pricing_target = pricing_target.model_copy(update={"persona_id": persona_id})
    # Resolve the pinned revisions before handing the scoped request to billing.
    internal = await resolve_scorecard_revision_ids(store, project.scope, body.scorecard_revision_ids)
    request_body = billing.QuoteRequest(
        pricing_target=pricing_target, scorecard_revision_ids=internal, judge_id=body.judge_id
    )

    async def price() -> QuoteOut:
        return await quote(request_body, project, settings, store)

    return await once(
        store,
        key,
        request,
        request_id,
        QuoteOut,
        start=price,
    )
