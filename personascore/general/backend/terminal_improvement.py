# pyright: strict
"""`pscore improve`: start, list, show and decide improvements of both kinds (docs/design/improve.md).

`start` begins a You revise improvement from a completed score; `write` (terminal_writing.py) runs AI writes. In
a terminal workspace a You revise improvement's versions are the later saved scores of the same page, card and
settings, as they are in the web app.
"""

from __future__ import annotations

import typer
from pydantic import BaseModel

from personascore.general.backend.store.improvements import Improvement, ImprovementDecision, PinnedScorecardRevision
from personascore.general.backend.terminal_context import Directory, ProjectId, read_project, read_record, run_foreground
from personascore.general.backend.terminal_installation import InstalledProject, open_project
from personascore.general.backend.terminal_io import OutPath, Output, OutputOption, Overwrite, check_output, write_result
from personascore.improvements.backend.foreground import AiImprovementReport
from personascore.improvements.backend.routes import (
    decide_improvement,
    get_improvement,
    list_improvements,
    start_human_improvement,
)
from personascore.improvements.backend.schemas import HumanImprovementRequest, ImprovementDetailOut, ImprovementOut
from personascore.ontology.backend.enums import ImprovementMode
from personascore.ontology.backend.ids import new_id
from personascore.scorecards.backend.improvement import is_revision, review_terminal_run
from personascore.scorecards.backend.terminal import SavedScoringReport

app = typer.Typer(no_args_is_help=True, help="Improve a page or content: you revise, or AI writes.")

IMPROVEMENTS = "improvements"
"""A terminal workspace's You revise improvements."""
REPORTS = "improvement-reports"
"""A terminal workspace's AI writes results (terminal_writing.py)."""
NOT_LATER = "Choose a later score for the same page, card revision, and grading settings."


def _summary(item: BaseModel) -> str:
    return f"{getattr(item, 'id', '')}  {getattr(item, 'name', '')}"


@app.command("start")
def start(
    name: str,
    starting: str,
    *,
    goal: str = "",
    workspace: Directory = None,
    project: ProjectId,
    output: OutputOption = Output.text,
) -> None:
    """Start a You revise improvement from a completed score made with one scorecard."""

    async def save() -> Improvement | ImprovementOut:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            request = HumanImprovementRequest(name=name, goal=goal, starting_version_id=starting)
            return await start_human_improvement(request, ws.project, ws.user, ws.store)
        base = await read_record(ws, scope, "runs", SavedScoringReport, starting)
        if review_terminal_run(base) is None:
            raise ValueError("Choose a completed score made with one scorecard.")
        evaluation = base.report.evaluations[0]
        # A saved card revision is pinned by its id; a card file's rubric is pinned in the score itself.
        revision = evaluation.scorecard_revision_id
        cards = [PinnedScorecardRevision(scorecard_revision_id=revision, name=evaluation.scorecard.name)] if revision else []
        improvement = Improvement(
            id=new_id("imp"),
            workspace_id=scope.workspace_id,
            project_id=scope.project_id,
            mode=ImprovementMode.human,
            name=name,
            goal=goal,
            cards=cards,
            starting_version_id=base.id,
            created_by="local",
        )
        return await ws.records(IMPROVEMENTS, Improvement).insert(scope, improvement)

    result = run_foreground(save())
    write_result(result, output, None, False, summary=_summary(result))


@app.command("decide")
def decide(
    improvement: str,
    version: str,
    note: str,
    *,
    workspace: Directory = None,
    project: ProjectId,
    output: OutputOption = Output.text,
) -> None:
    """Record the version the team chose, and why. An improvement is decided once."""

    async def save() -> Improvement | ImprovementOut:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        decision = ImprovementDecision(version_id=version, note=note)
        if isinstance(ws, InstalledProject):
            return await decide_improvement(improvement, decision, ws.project, ws.store)
        # Portable decisions compare saved foreground reports; web decisions compare completed worker jobs.
        before = await read_record(ws, scope, IMPROVEMENTS, Improvement, improvement)
        if before.decision is not None:
            raise ValueError("A decision has already been recorded.")
        # The chosen version must be a later grade of the same page with the same scorecard as the starting one.
        base = await read_record(ws, scope, "runs", SavedScoringReport, before.starting_version_id or "")
        changed = await read_record(ws, scope, "runs", SavedScoringReport, version)
        base_key, revised_key = review_terminal_run(base), review_terminal_run(changed)
        if (
            base_key is None
            or revised_key is None
            or not is_revision(base_key, revised_key, started=base.created_at, revised=changed.created_at)
        ):
            raise ValueError(NOT_LATER)
        # Recorded once: the record is replaced only from its undecided state.
        return await ws.records(IMPROVEMENTS, Improvement).replace(
            scope, before, before.model_copy(update={"decision": decision})
        )

    result = run_foreground(save())
    write_result(result, output, None, False, summary=_summary(result))


@app.command("list")
def list_all(*, workspace: Directory = None, project: ProjectId, output: OutputOption = Output.text) -> None:
    """List the selected project's improvements."""

    async def fetch() -> list[Improvement] | list[ImprovementOut]:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            return await list_improvements(ws.project, ws.store)
        return await ws.records(IMPROVEMENTS, Improvement).list(scope, newest_first=True)

    result = run_foreground(fetch())
    write_result(result, output, None, False, summary="\n".join(_summary(item) for item in result))


@app.command("show")
def show(
    improvement: str,
    *,
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Show one improvement: its versions, best first, and any decision."""
    check_output(out, overwrite)

    async def read() -> Improvement | AiImprovementReport | ImprovementDetailOut:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            return await get_improvement(improvement, ws.project, ws.store)
        report = await ws.records(REPORTS, AiImprovementReport).get(scope, improvement)
        return report or await read_record(ws, scope, IMPROVEMENTS, Improvement, improvement)

    write_result(run_foreground(read()), output, out, overwrite)
