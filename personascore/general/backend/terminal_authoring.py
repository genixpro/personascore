# pyright: strict
"""Foreground project, committee, and rubric authoring commands."""

from __future__ import annotations

from pathlib import Path

import typer

from personascore.general.backend.config import get_settings
from personascore.general.backend.store.committees import Committee
from personascore.general.backend.store.personas import Persona
from personascore.general.backend.store.projects import Product
from personascore.general.backend.store.research import PersonaResearch
from personascore.general.backend.store.scorecards import CardContent, Scorecard, ScorecardSource
from personascore.general.backend.terminal_context import (
    Directory,
    ProjectFile,
    ProjectId,
    foreground_llm,
    portable_project,
    read_project,
    read_record,
    run_foreground,
)
from personascore.general.backend.terminal_installation import InstalledProject, open_project
from personascore.general.backend.terminal_io import (
    OutPath,
    Output,
    OutputOption,
    Overwrite,
    check_output,
    read_model,
    write_result,
)
from personascore.general.backend.terminal_workspace import Workspace
from personascore.ontology.backend.enums import ScorecardSourceKind
from personascore.ontology.backend.ids import new_id
from personascore.scorecards.backend.drafts import AuthoringInputs, DraftRequest, draft_rubric, start_draft
from personascore.workspace.backend.analysis import UNREADABLE, read_product
from personascore.workspace.backend.routes import put_product
from personascore.workspace.backend.schemas import ProductUpdate


class TerminalProgress:
    """Render a processing stage once without persisting a job."""

    def __init__(self) -> None:
        self._stage = ""

    async def start(self, stage: str) -> None:
        """Render the first stage immediately."""
        await self.set(stage=stage)

    async def set(self, **fields: object) -> None:
        """Report a changed stage to stderr."""
        stage = fields.get("stage")
        if isinstance(stage, str) and stage != self._stage:
            self._stage = stage
            typer.echo(stage, err=True)


def register(project: typer.Typer, scorecard: typer.Typer) -> None:
    """Attach authoring commands to the appropriate product command groups."""
    project.command("set-brief")(set_brief)
    project.command("analyze")(analyze)
    scorecard.command("show")(show_card)
    scorecard.command("list")(list_cards)
    scorecard.command("revise")(revise_card)
    scorecard.command("archive")(archive_card)
    scorecard.command("draft")(draft)


def set_brief(
    brief: Path,
    *,
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Replace a saved project's brief from JSON or YAML."""
    check_output(out, overwrite)

    async def save() -> Product:
        ws = await open_project(workspace, project)
        if isinstance(ws, InstalledProject):
            result = await put_product(read_model(brief, ProductUpdate), ws.project, ws.store)
            return Product.model_validate(result.product.model_dump())
        # The portable project also holds metadata, so replace its brief with a guarded edit.
        scope = ws.scope(project)
        before = await read_record(ws, scope, "projects", ProjectFile, project)
        after = before.model_copy(update={"product": read_model(brief, Product)})
        stored = await ws.records("projects", ProjectFile).replace(scope, before, after)
        return stored.product

    write_result(run_foreground(save()), output, out, overwrite)


def analyze(
    url: str,
    *,
    brief: Path | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Analyze a public product site and emit a portable brief for review."""
    check_output(out, overwrite)

    async def read() -> Product:
        from personascore.general.backend.llm.runtime import LlmRun  # noqa: PLC0415  # Invoke only on model calls.

        seed = read_model(brief, Product) if brief else Product()
        typer.echo("Reading the product website…", err=True)
        llm = LlmRun()
        try:
            result = await read_product(llm, get_settings(), url, seed.brief)
        finally:
            await llm.aclose()
        if result is None:
            raise ValueError(UNREADABLE)
        return Product(url=url, brief=result.brief, category=result.category, alternatives=result.alternatives)

    write_result(run_foreground(read()), output, out, overwrite)


def show_card(
    card: str,
    *,
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Read a saved revision by ID, including historical revisions."""

    async def show() -> Scorecard:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        return await read_record(ws, scope, "scorecards", Scorecard, card)

    write_result(run_foreground(show()), output, out, overwrite)


def list_cards(
    *,
    project: ProjectId,
    workspace: Directory = None,
    archived: bool = False,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Read the current revision of each active or archived scorecard."""

    async def collect() -> list[Scorecard]:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        return await ws.scorecards.list_current(scope, archived=archived)

    result = run_foreground(collect())
    write_result(result, output, out, overwrite, summary="\n".join(f"{card.id}  {card.name}" for card in result))


async def _change_card(workspace: Path | None, project: str, card: str, *, definition: Path | None) -> Scorecard:
    ws = await open_project(workspace, project)
    scope = (await read_project(ws, project)).scope
    before = await read_record(ws, scope, "scorecards", Scorecard, card)
    after = read_model(definition, CardContent) if definition else before.content().model_copy(update={"archived": True})
    # Resolve shared persona and committee references before creating a new immutable revision.
    if isinstance(ws, InstalledProject) and definition is not None:
        after = await ws.validate_card(after)
    result = await ws.scorecards.revise(scope, before, after)
    if result is None:
        raise ValueError("The scorecard changed. Specify its current revision.")
    if isinstance(ws, InstalledProject):
        await ws.store.events.append(scope.project_id, ["scorecards"])
    return result


def revise_card(
    card: str,
    definition: Path,
    *,
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Append a revision from a portable definition."""
    check_output(out, overwrite)
    result = run_foreground(_change_card(workspace, project, card, definition=definition))
    write_result(result, output, out, overwrite, summary=f"{result.id}  {result.name}")


def archive_card(
    card: str,
    *,
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Archive a scorecard by appending an archived revision."""
    check_output(out, overwrite)
    result = run_foreground(_change_card(workspace, project, card, definition=None))
    write_result(result, output, out, overwrite, summary=f"{result.id}  {result.name} archived")


async def _inputs(ws: Workspace | InstalledProject, project: str, committee: str) -> AuthoringInputs:
    scope = ws.scope(project)
    roster = await read_record(ws, scope, "committees", Committee, committee)
    all_research = await ws.records("research", PersonaResearch).list(scope)
    latest = {result.persona_id: result for result in all_research}
    sources = AuthoringInputs([], [])
    # Read research once and use the saved committee weights for its members.
    for member in roster.members:
        if member.persona_id is None:
            raise ValueError("The local committee needs project personas.")
        persona = await read_record(ws, scope, "personas", Persona, member.persona_id)
        sources.sources.append((persona, latest.get(persona.id), member.weight))
    if not sources.sources:
        raise ValueError("Add a persona to the committee before drafting.")
    return sources


def draft(
    name: str,
    description: str,
    *,
    brief: Path | None = None,
    workspace: Path | None = None,
    project: str | None = None,
    committee: str | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Generate a calibrated rubric from a brief or a saved project and optional committee."""
    check_output(out, overwrite)

    async def generate() -> CardContent:
        ws = await open_project(workspace, project) if project is not None else None
        if workspace is not None and project is None:
            raise ValueError("Pass --project when selecting a workspace.")
        if ws is not None and project is not None and brief is None:
            target = await read_project(ws, project)
        elif brief is not None and workspace is None and project is None and committee is None:
            target = portable_project(brief)
        else:
            raise ValueError("Pass --brief or select a saved --project.")
        # Resolve optional committee evidence in the workspace before calibration.
        source = ScorecardSource()
        inputs = AuthoringInputs([], [])
        if committee is not None:
            source = ScorecardSource(kind=ScorecardSourceKind.committee, committee_id=committee)
            if isinstance(ws, Workspace):
                inputs = await _inputs(ws, target.id, committee)
        # Drafting emits a proposal, so importing it remains an explicit choice.
        request = DraftRequest(request_id=new_id("draft"), name=name, description=description, source=source)
        if isinstance(ws, InstalledProject):
            job = await start_draft(ws.store, get_settings(), target, ws.user.uid, request)
            await ws.wait(job)
            saved = await ws.store.scorecard_drafts.for_job(target.scope, job.id)
            if saved is None or not saved.criteria:
                raise ValueError("No usable rubric was generated.")
            return CardContent(
                name=name,
                description=description,
                source=source,
                shared_versions=saved.shared_versions,
                criteria=saved.criteria,
                calibration=saved.calibration,
            )
        # Portable proposals keep their complete calibration in the returned file.
        llm = foreground_llm(ws, target.scope)
        try:
            criteria, calibration = await draft_rubric(
                llm, get_settings(), TerminalProgress(), target, request, inputs=inputs
            )
        finally:
            await llm.aclose()
        if not criteria:
            raise ValueError("No usable rubric was generated.")
        return CardContent(
            name=request.name, description=request.description, source=source, criteria=criteria, calibration=calibration
        )

    write_result(run_foreground(generate()), output, out, overwrite)
