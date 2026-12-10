# pyright: strict
"""The Improve destination saves intentional goals independently of ordinary scoring history."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from personascore.general.backend.api.schemas import AddressedOut
from personascore.general.backend.store import Store
from personascore.general.backend.store.loops import ImprovementLoop, LoopDecision, LoopGoal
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

router = APIRouter(prefix="/api/projects/{project_id}/loops")


class LoopOut(AddressedOut, LoopGoal):
    """A goal a teammate can resume from Improve."""

    id: Annotated[str, id_pattern("loop")] = Field(description="The saved loop identifier.")
    outcome: LoopDecision | None = Field(description="Recorded outcome, or null while the goal is active.")


async def _completed_single(store: Store, scope: ProjectScope, run_id: str) -> ScoreRun | None:
    """Improve uses a completed run with one scored card as evidence."""
    run = await store.score_runs.get(scope, run_id)
    if run is None or len(run.cards) != 1 or run.cards[0].score is None:
        return None
    job = await store.jobs.get(scope, run.job_id)
    return run if job is not None and job.state == JobState.done else None


@router.get("", response_model=list[LoopOut])
async def list_loops(project: Project = Depends(load_project), store: Store = Depends(get_store)) -> list[LoopOut]:
    """List only work explicitly started by a member of this project."""
    scope = project.scope
    valid = {run.id for run in await store.score_runs.list_card_runs(scope) if len(run.cards) == 1}
    return [
        await addressed(store, scope, SidKind.loop, LoopOut.model_validate(loop, from_attributes=True))
        for loop in await store.loops.list(scope, newest_first=True)
        if loop.baseline in valid and (loop.outcome is None or loop.outcome.revision in valid)
    ]


@router.post("", response_model=LoopOut, status_code=201)
async def start_loop(body: LoopGoal, project: Project = Depends(load_project), store: Store = Depends(get_store)) -> LoopOut:
    """Anchor a named goal to an existing usable score in this project."""
    if await _completed_single(store, project.scope, body.baseline) is None:
        raise HTTPException(409, "Choose a completed baseline scored with one scorecard.")
    loop = ImprovementLoop(id=new_id("loop"), **project.scope.filter(), **body.model_dump())
    await store.loops.insert(project.scope, loop)
    return await addressed(store, project.scope, SidKind.loop, LoopOut.model_validate(loop, from_attributes=True))


@router.post("/{loop_id}/decision")
async def finish_loop(
    loop_id: str, body: LoopDecision, project: Project = Depends(load_project), store: Store = Depends(get_store)
) -> LoopOut:
    """Pin the later evidence and save the team's decision without computing a misleading delta."""
    scope = project.scope
    loop = await store.loops.get(scope, loop_id)
    if loop is None:
        raise HTTPException(404, "That loop was not found.")
    # Validate both evidence pins inside this project before recording a final decision.
    baseline = await _completed_single(store, scope, loop.baseline)
    revision = await _completed_single(store, scope, body.revision)
    if (
        baseline is None
        or revision is None
        or not is_revision(
            review_web_run(baseline), review_web_run(revision), started=baseline.created_at, revised=revision.created_at
        )
    ):
        raise HTTPException(409, "Choose a later score for the same page, card revision, and grading settings.")
    if not await store.loops.finish(scope, loop_id, body):
        raise HTTPException(409, "A teammate has already recorded the decision.")
    out = LoopOut(id=loop.id, goal=loop.goal, baseline=loop.baseline, outcome=body)
    return await addressed(store, scope, SidKind.loop, out)
