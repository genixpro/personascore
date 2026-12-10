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
    resolve_scorecard_revision_ids,
)
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import FileStore, Store, get_files
from personascore.general.backend.store.api_keys import KeyInfo
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.references import target
from personascore.general.backend.store.score_runs import MAX_RUN_CARDS
from personascore.general.backend.tenancy.api_keys import key_project
from personascore.general.backend.tenancy.auth import User, get_store
from personascore.ontology.backend.ids import ScorecardId, ScorecardRevisionId
from personascore.ontology.backend.sids import ScorecardRevisionSid, SidKind
from personascore.scorecards.backend import routes
from personascore.scorecards.backend.schemas import RunRequest, ScorecardRunCreate, ScoreRunDetailOut, ScoreRunOut

router = APIRouter(prefix="/api/v1", tags=["scorecards"], responses=ERROR_RESPONSES, route_class=PublicRoute)


@router.get(
    "/projects/{project_id}/score-runs",
    operation_id="list_score_runs",
    dependencies=[Depends(require("read"))],
)
async def list_runs(
    project: Project = Depends(key_project), store: Store = Depends(get_store), cursor: Cursor = None, limit: Limit = 50
) -> Page[ScoreRunOut]:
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

    scorecard_revision_ids: list[ScorecardRevisionSid] = Field(
        min_length=1, max_length=MAX_RUN_CARDS, description="Current scorecard revision SIDs, in selection order."
    )


@router.post(
    "/projects/{project_id}/score-runs",
    operation_id="start_score_run",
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
) -> ScoreRunOut:
    """Score a page with the selected scorecards using one capture. Requires run permission."""
    require_quote(body.quote_id)
    internal = await resolve_scorecard_revision_ids(store, project.scope, body.scorecard_revision_ids)
    selection = ScorecardRunCreate(**body.model_dump(exclude={"scorecard_revision_ids"}), scorecard_revision_ids=internal)
    result = await once(
        store,
        key,
        request,
        request_id,
        ScoreRunOut,
        start=lambda: routes.start(selection, project=project, user=User(user_id=key.id), store=store, settings=settings),
    )
    response.headers["Location"] = f"/api/v1/projects/{project.id}/jobs/{result.job.id}"
    return result


@router.get(
    "/projects/{project_id}/score-runs/{run_id}",
    operation_id="get_score_run",
    dependencies=[Depends(require("read"))],
)
async def get_run(
    run_id: str, project: Project = Depends(key_project), store: Store = Depends(get_store)
) -> ScoreRunDetailOut:
    """Retrieve a score run with its evaluations, evidence and capture. Requires read permission."""
    return await routes.get_run(run_id=run_id, project=project, store=store)


@router.get(
    "/projects/{project_id}/score-runs/{run_id}/cover",
    operation_id="get_score_run_cover",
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

    scorecard_id: ScorecardId = Field(description="The scorecard's stable id.")
    scorecard_revision_id: ScorecardRevisionId = Field(description="The current revision's id.")
    name: str = Field(description="The scorecard name.")
    revision_number: int = Field(description="The revision number.")


class ScorecardLibraryEntry(BaseModel):
    """A stable scorecard and its currently published revision."""

    scorecard_id: ScorecardId = Field(description="Stable library identifier.")
    current_revision_id: ScorecardRevisionId = Field(description="Current published revision.")
    name: str = Field(description="Current display name of the scorecard.")
    archived: bool = Field(description="Whether the scorecard is unavailable for new runs.")


@router.get("/projects/{project_id}/scorecards", operation_id="list_scorecards", dependencies=[Depends(require("read"))])
async def list_scorecards(
    project: Project = Depends(key_project), store: Store = Depends(get_store)
) -> list[ScorecardLibraryEntry]:
    """List the project's scorecards and their current revisions."""
    return [
        ScorecardLibraryEntry(
            scorecard_id=card.scorecard_id,
            current_revision_id=card.id,
            name=card.name,
            archived=card.archived,
        )
        for card in await store.scorecards.list_current(project.scope, archived=True)
    ]


@router.get(
    "/projects/{project_id}/runnable-scorecard-revisions",
    operation_id="list_runnable_scorecard_revisions",
    dependencies=[Depends(require("read"))],
)
async def list_runnable_scorecard_revisions(
    project: Project = Depends(key_project), store: Store = Depends(get_store)
) -> list[ScorecardChoice]:
    """List current revisions available to quote and score."""
    return [
        ScorecardChoice(
            scorecard_id=card.scorecard_id,
            scorecard_revision_id=card.id,
            name=card.name,
            revision_number=card.revision_number,
        )
        for card in await store.scorecards.list_current(project.scope)
    ]
