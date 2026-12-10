# pyright: strict
"""The Improve destination saves intentional goals independently of ordinary scoring history."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from personascore.general.backend.api.schemas import AddressedOut
from personascore.general.backend.store import Store
from personascore.general.backend.store.loops import ImprovementDecision, ImprovementLoop, ImprovementLoopCreate
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.score_runs import ScoreRun
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.references import addressed
from personascore.general.backend.tenancy.scope import load_project
from personascore.ontology.backend.enums import JobState
from personascore.ontology.backend.ids import id_pattern, new_id
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sids import SidKind
from personascore.scorecards.backend.improvement import is_revision, review_web_run

router = APIRouter(prefix="/api/projects/{project_id}/improvement-loops")


class ImprovementLoopOut(AddressedOut, ImprovementLoopCreate):
    """A goal a teammate can resume from Improve."""

    id: Annotated[str, id_pattern("loop")] = Field(description="The saved loop identifier.")
    decision: ImprovementDecision | None = Field(description="Recorded outcome, or null while the goal is active.")


async def _completed_single(store: Store, scope: ProjectScope, run_id: str) -> ScoreRun | None:
    """Improve uses a completed run with one scored card as evidence."""
    run = await store.score_runs.get(scope, run_id)
    if run is None or len(run.cards) != 1 or run.cards[0].score is None:
        return None
    job = await store.jobs.get(scope, run.job_id)
    return run if job is not None and job.state == JobState.done else None


@router.get("", response_model=list[ImprovementLoopOut])
async def list_improvement_loops(
    project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> list[ImprovementLoopOut]:
    """List only work explicitly started by a member of this project."""
    scope = project.scope
    valid = {run.id for run in await store.score_runs.list_card_runs(scope) if len(run.cards) == 1}
    return [
        await addressed(store, scope, SidKind.loop, ImprovementLoopOut.model_validate(loop, from_attributes=True))
        for loop in await store.improvement_loops.list(scope, newest_first=True)
        if loop.baseline_run_id in valid and (loop.decision is None or loop.decision.comparison_run_id in valid)
    ]


@router.post("", response_model=ImprovementLoopOut, status_code=201)
async def create_improvement_loop(
    body: ImprovementLoopCreate, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> ImprovementLoopOut:
    """Anchor a named goal to an existing usable score in this project."""
    if await _completed_single(store, project.scope, body.baseline_run_id) is None:
        raise HTTPException(409, "Choose a completed baseline scored with one scorecard.")
    loop = ImprovementLoop(id=new_id("loop"), **project.scope.filter(), **body.model_dump())
    await store.improvement_loops.insert(project.scope, loop)
    return await addressed(store, project.scope, SidKind.loop, ImprovementLoopOut.model_validate(loop, from_attributes=True))


@router.post("/{loop_id}/decision")
async def record_improvement_decision(
    loop_id: str, body: ImprovementDecision, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> ImprovementLoopOut:
    """Pin the later evidence and save the team's decision without computing a misleading delta."""
    scope = project.scope
    loop = await store.improvement_loops.get(scope, loop_id)
    if loop is None:
        raise HTTPException(404, "That loop was not found.")
    # Validate both evidence pins inside this project before recording a final decision.
    baseline = await _completed_single(store, scope, loop.baseline_run_id)
    revision = await _completed_single(store, scope, body.comparison_run_id)
    if (
        baseline is None
        or revision is None
        or not is_revision(
            review_web_run(baseline), review_web_run(revision), started=baseline.created_at, revised=revision.created_at
        )
    ):
        raise HTTPException(409, "Choose a later score for the same page, card revision, and grading settings.")
    if not await store.improvement_loops.record_decision(scope, loop_id, body):
        raise HTTPException(409, "A teammate has already recorded the decision.")
    out = ImprovementLoopOut(id=loop.id, goal=loop.goal, baseline_run_id=loop.baseline_run_id, decision=body)
    return await addressed(store, scope, SidKind.loop, out)
