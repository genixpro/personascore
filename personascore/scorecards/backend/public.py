# pyright: strict
"""Version-one scorecards operations available to customer integrations."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from personascore.general.backend.api.public_contract import (
    ERROR_RESPONSES,
    Cursor,
    Limit,
    Page,
    PublicRoute,
    RetryId,
    once,
    require,
    require_quote,
    resolve_scorecard_ids,
)
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import FileStore, Store, get_files
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import target
from personascore.general.backend.store.score_runs import MAX_RUN_CARDS
from personascore.general.backend.tenancy.api_keys import key_project
from personascore.general.backend.tenancy.auth import User, get_store
from personascore.ontology.backend.ids import ScorecardId
from personascore.ontology.backend.sids import ScorecardRevisionSid, SidKind
from personascore.scorecards.backend import routes
from personascore.scorecards.backend.schemas import RunRequest, ScorecardRunCreate, ScorecardRunDetailOut, ScorecardRunOut

router = APIRouter(prefix="/api/v1", tags=["scorecards"], responses=ERROR_RESPONSES, route_class=PublicRoute)


@router.get(
    "/projects/{project_id}/score-runs",
    operation_id="list_runs",
    dependencies=[Depends(require("read"))],
)
async def list_runs(
    project: Project = Depends(key_project), store: Store = Depends(get_store), cursor: Cursor = None, limit: Limit = 50
) -> Page[ScorecardRunOut]:
    """List the project's scoring runs. Requires read permission."""
    scope = project.scope
    if cursor is not None:
        cursor = await target(store, scope, SidKind.run, cursor)
        if cursor is None:
            raise HTTPException(422, "Invalid page cursor.")
    runs, next_cursor = await store.score_runs.page(scope, cursor, limit)
    jobs = await store.jobs.for_ids(scope, [run.job_id for run in runs])
    return Page(
        items=[await routes.run_out(store, scope, run, job) for run in runs if (job := jobs.get(run.job_id))],
        next_cursor=next_cursor,
    )


class PublicRunRequest(RunRequest):
    """Start scoring with current revision references from the scorecard listing."""

    scorecard_ids: list[ScorecardRevisionSid] = Field(
        min_length=1, max_length=MAX_RUN_CARDS, description="Current scorecard revision SIDs, in selection order."
    )


@router.post(
    "/projects/{project_id}/score-runs",
    operation_id="post_run",
    status_code=201,
)
async def post_run(
    *,
    request: Request,
    response: Response,
    request_id: RetryId,
    body: PublicRunRequest,
    project: Project = Depends(key_project),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
    key: KeyInfo = Depends(require("run")),
) -> ScorecardRunOut:
    """Score a page with the selected scorecards using one capture. Requires run permission."""
    require_quote(body.quote_id)
    internal = await resolve_scorecard_ids(store, project.scope, body.scorecard_ids)
    selection = ScorecardRunCreate(**body.model_dump(exclude={"scorecard_ids"}), scorecard_ids=internal)
    result = await once(
        store,
        key,
        request,
        request_id,
        ScorecardRunOut,
        start=lambda: routes.start(selection, project=project, user=User(uid=key.id), store=store, settings=settings),
    )
    response.headers["Location"] = f"/api/v1/projects/{project.id}/jobs/{result.job.id}"
    return result


@router.get(
    "/projects/{project_id}/score-runs/{run_id}",
    operation_id="get_run",
    dependencies=[Depends(require("read"))],
)
async def get_run(
    run_id: str, project: Project = Depends(key_project), store: Store = Depends(get_store)
) -> ScorecardRunDetailOut:
    """Retrieve a score run with its evaluations, evidence and capture. Requires read permission."""
    return await routes.get_run(run_id=run_id, project=project, store=store)


@router.get(
    "/projects/{project_id}/score-runs/{run_id}/cover",
    operation_id="get_run_cover",
    dependencies=[Depends(require("read"))],
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}},
)
async def get_run_cover(
    run_id: str,
    project: Project = Depends(key_project),
    store: Store = Depends(get_store),
    files: FileStore = Depends(get_files),
) -> Response:
    """Retrieve the retained first page of a website or document evaluation."""
    return await routes.run_cover(run_id, project, store, files)


class ScorecardChoice(BaseModel):
    """A current revision that can be quoted and run."""

    id: ScorecardId = Field(description="The current revision's id.")
    name: str = Field(description="The scorecard name.")
    version: int = Field(description="The revision number.")


@router.get("/projects/{project_id}/scorecards", operation_id="list_scorecards", dependencies=[Depends(require("read"))])
async def list_scorecards(
    project: Project = Depends(key_project), store: Store = Depends(get_store)
) -> list[ScorecardChoice]:
    """List the project's current, runnable scorecards."""
    return [
        ScorecardChoice(id=card.id, name=card.name, version=card.version)
        for card in await store.scorecards.list_current(project.scope)
    ]
