# pyright: strict
"""Record improvement decisions around comparable saved terminal score runs."""

from __future__ import annotations

import typer

from personascore.general.backend.store.loops import ImprovementLoop, LoopDecision, LoopGoal
from personascore.general.backend.terminal_context import Directory, ProjectId, read_project, read_record, run_foreground
from personascore.general.backend.terminal_installation import InstalledProject, open_project
from personascore.general.backend.terminal_io import Output, OutputOption, write_result
from personascore.ontology.backend.ids import new_id
from personascore.scorecards.backend.improvement import is_revision, review_terminal_run
from personascore.scorecards.backend.loop_routes import LoopOut, finish_loop, list_loops, start_loop
from personascore.scorecards.backend.terminal import SavedGrade

app = typer.Typer(no_args_is_help=True, help="Start and review improvement goals for completed scores.")


@app.command("start")
def start(
    goal: str, baseline: str, *, workspace: Directory = None, project: ProjectId, output: OutputOption = Output.text
) -> None:
    """Record a goal for a baseline scored with one card."""

    async def save() -> ImprovementLoop | LoopOut:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            return await start_loop(LoopGoal(goal=goal, baseline=baseline), ws.project, ws.store)
        base = await read_record(ws, scope, "runs", SavedGrade, baseline)
        if review_terminal_run(base) is None:
            raise ValueError("Choose a completed baseline scored with one scorecard.")
        # Save a goal only after verifying it can be compared to a future revision.
        request = LoopGoal(goal=goal, baseline=base.id)
        loop = ImprovementLoop(
            id=new_id("loop"), org_id=scope.org_id, project_id=scope.project_id, goal=request.goal, baseline=request.baseline
        )
        return await ws.records("loops", ImprovementLoop).insert(scope, loop)

    result = run_foreground(save())
    write_result(result, output, None, False, summary=f"{result.id}  {result.goal}")


@app.command("finish")
def finish(
    loop: str,
    revision: str,
    decision: str,
    *,
    workspace: Directory = None,
    project: ProjectId,
    output: OutputOption = Output.text,
) -> None:
    """Record a decision backed by a later comparable score."""

    async def save() -> ImprovementLoop | LoopOut:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            return await finish_loop(loop, LoopDecision(revision=revision, decision=decision), ws.project, ws.store)
        # Portable decisions compare saved foreground reports; web decisions compare completed worker jobs.
        before = await read_record(ws, scope, "loops", ImprovementLoop, loop)
        if before.outcome is not None:
            raise ValueError("A decision has already been recorded.")
        base = await read_record(ws, scope, "runs", SavedGrade, before.baseline)
        changed = await read_record(ws, scope, "runs", SavedGrade, revision)
        base_key, revised_key = review_terminal_run(base), review_terminal_run(changed)
        # Compare the settings pinned to both runs before attempting the atomic decision update.
        if (
            base_key is None
            or revised_key is None
            or not is_revision(base_key, revised_key, started=base.created_at, revised=changed.created_at)
        ):
            raise ValueError("Choose a later score for the same page, card revision, and grading settings.")
        outcome = LoopDecision(revision=changed.id, decision=decision)
        return await ws.records("loops", ImprovementLoop).replace(
            scope, before, before.model_copy(update={"outcome": outcome})
        )

    write_result(run_foreground(save()), output, None, False)


@app.command("list")
def list_goals(*, workspace: Directory = None, project: ProjectId, output: OutputOption = Output.text) -> None:
    """List the selected project's improvement goals."""

    async def fetch() -> list[ImprovementLoop] | list[LoopOut]:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            return await list_loops(ws.project, ws.store)
        return await ws.records("loops", ImprovementLoop).list(scope, newest_first=True)

    result = run_foreground(fetch())
    write_result(result, output, None, False, summary="\n".join(f"{loop.id}  {loop.goal}" for loop in result))
