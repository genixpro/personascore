# pyright: strict
"""Record improvement decisions around comparable saved terminal score runs."""

from __future__ import annotations

import typer

from personascore.general.backend.store.loops import ImprovementDecision, ImprovementLoop, ImprovementLoopCreate
from personascore.general.backend.terminal_context import Directory, ProjectId, read_project, read_record, run_foreground
from personascore.general.backend.terminal_installation import InstalledProject, open_project
from personascore.general.backend.terminal_io import Output, OutputOption, write_result
from personascore.ontology.backend.ids import new_id
from personascore.scorecards.backend.improvement import is_revision, review_terminal_run
from personascore.scorecards.backend.loop_routes import (
    ImprovementLoopOut,
    create_improvement_loop,
    list_improvement_loops,
    record_improvement_decision,
)
from personascore.scorecards.backend.terminal import SavedScoringReport

app = typer.Typer(no_args_is_help=True, help="Start and review improvement goals for completed scores.")


@app.command("start")
def start(
    goal: str, baseline_run_id: str, *, workspace: Directory = None, project: ProjectId, output: OutputOption = Output.text
) -> None:
    """Record a goal for a baseline scored with one card."""

    async def save() -> ImprovementLoop | ImprovementLoopOut:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            return await create_improvement_loop(
                ImprovementLoopCreate(goal=goal, baseline_run_id=baseline_run_id), ws.project, ws.store
            )
        base = await read_record(ws, scope, "runs", SavedScoringReport, baseline_run_id)
        if review_terminal_run(base) is None:
            raise ValueError("Choose a completed baseline scored with one scorecard.")
        # Save a goal only after verifying it can be compared to a future revision.
        request = ImprovementLoopCreate(goal=goal, baseline_run_id=base.id)
        loop = ImprovementLoop(
            id=new_id("loop"),
            workspace_id=scope.workspace_id,
            project_id=scope.project_id,
            goal=request.goal,
            baseline_run_id=request.baseline_run_id,
        )
        return await ws.records("improvement_loops", ImprovementLoop).insert(scope, loop)

    result = run_foreground(save())
    write_result(result, output, None, False, summary=f"{result.id}  {result.goal}")


@app.command("record-decision")
def record_decision(
    loop: str,
    comparison_run_id: str,
    note: str,
    *,
    workspace: Directory = None,
    project: ProjectId,
    output: OutputOption = Output.text,
) -> None:
    """Record a decision backed by a later comparable score."""

    async def save() -> ImprovementLoop | ImprovementLoopOut:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            return await record_improvement_decision(
                loop, ImprovementDecision(comparison_run_id=comparison_run_id, note=note), ws.project, ws.store
            )
        # Portable decisions compare saved foreground reports; web decisions compare completed worker jobs.
        before = await read_record(ws, scope, "improvement_loops", ImprovementLoop, loop)
        if before.decision is not None:
            raise ValueError("A decision has already been recorded.")
        base = await read_record(ws, scope, "runs", SavedScoringReport, before.baseline_run_id)
        changed = await read_record(ws, scope, "runs", SavedScoringReport, comparison_run_id)
        base_key, revised_key = review_terminal_run(base), review_terminal_run(changed)
        # Compare the settings pinned to both runs before attempting the atomic decision update.
        if (
            base_key is None
            or revised_key is None
            or not is_revision(base_key, revised_key, started=base.created_at, revised=changed.created_at)
        ):
            raise ValueError("Choose a later score for the same page, card revision, and grading settings.")
        outcome = ImprovementDecision(comparison_run_id=changed.id, note=note)
        return await ws.records("improvement_loops", ImprovementLoop).replace(
            scope, before, before.model_copy(update={"decision": outcome})
        )

    write_result(run_foreground(save()), output, None, False)


@app.command("list")
def list_goals(*, workspace: Directory = None, project: ProjectId, output: OutputOption = Output.text) -> None:
    """List the selected project's improvement goals."""

    async def fetch() -> list[ImprovementLoop] | list[ImprovementLoopOut]:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            return await list_improvement_loops(ws.project, ws.store)
        return await ws.records("improvement_loops", ImprovementLoop).list(scope, newest_first=True)

    result = run_foreground(fetch())
    write_result(result, output, None, False, summary="\n".join(f"{loop.id}  {loop.goal}" for loop in result))
