# pyright: strict
"""Product commands for pscore. The checkout's launcher selects this runtime for foreground operations."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer
from pydantic import BaseModel

from personascore.general.backend import terminal_authoring, terminal_improvement, terminal_optimization
from personascore.general.backend.config import get_settings
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store.committees import Committee, CommitteeMember
from personascore.general.backend.store.personas import Persona
from personascore.general.backend.store.projects import Product, Project
from personascore.general.backend.store.research import PersonaResearch
from personascore.general.backend.store.scorecards import CardContent, Scorecard
from personascore.general.backend.terminal_context import (
    Directory,
    ProjectFile,
    ProjectId,
    foreground_llm,
    portable_project,
    read_project,
    read_record,
    run_foreground,
    scope_fields,
)
from personascore.general.backend.terminal_io import (
    OutPath,
    Output,
    OutputOption,
    Overwrite,
    check_output,
    read_model,
    write_result,
)
from personascore.general.backend.terminal_views import register_views
from personascore.general.backend.terminal_workspace import Workspace
from personascore.ontology.backend.enums import CardOrigin, CardTemplate, Viewport
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import OrgScope
from personascore.personas.backend.committees import committee_patch
from personascore.personas.backend.research import research_persona
from personascore.personas.backend.schemas import CommitteeCreate, CommitteeEdit, PersonaCreate
from personascore.personas.backend.suggestions import suggest_personas
from personascore.scorecards.backend.templates import template_criteria
from personascore.scorecards.backend.terminal import MAX_PDF_BYTES, DocumentGrade, SavedGrade, grade_document

if TYPE_CHECKING:
    from personascore.ontology.backend.scope import ProjectScope

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False, add_completion=False)
workspace_app = typer.Typer(no_args_is_help=True, help="Initialize a directory for local project records.")
project_app = typer.Typer(no_args_is_help=True, help="Create and inspect local projects.")
persona_app = typer.Typer(no_args_is_help=True, help="Generate, add, and inspect project personas.")
committee_app = typer.Typer(no_args_is_help=True, help="Create and inspect local persona committees.")
scorecard_app = typer.Typer(no_args_is_help=True, help="Create and save scorecard definitions.")
score_app = typer.Typer(no_args_is_help=True, help="Grade public pages or local evidence and inspect results.")
app.add_typer(workspace_app, name="workspace")
app.add_typer(project_app, name="project")
app.add_typer(persona_app, name="persona")
app.add_typer(committee_app, name="committee")
app.add_typer(scorecard_app, name="scorecard")
app.add_typer(score_app, name="score")
terminal_authoring.register(project_app, scorecard_app)
app.add_typer(terminal_optimization.format_app, name="content-format")
app.add_typer(terminal_optimization.optimize_app, name="optimize")
app.add_typer(terminal_improvement.app, name="improve")
register_views(persona_app, "personas", Persona)
register_views(persona_app, "research", PersonaResearch, list_name="research-list", show_name="research-show")
register_views(committee_app, "committees", Committee)
register_views(score_app, "runs", SavedGrade, show_name=None)


def _new_persona(scope: ProjectScope, seed: PersonaCreate) -> Persona:
    """Apply workspace ownership to a portable persona definition."""
    return Persona.model_validate({"id": new_id("per"), "created_by": "local", **scope_fields(scope), **seed.model_dump()})


@workspace_app.command("init")
def initialize(directory: Annotated[Path, typer.Argument()] = Path.cwd()) -> None:
    """Initialize a workspace inside DIRECTORY."""
    try:
        ws = Workspace.open(directory, create=True)
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Workspace ready in {ws.root}")


@project_app.command("create")
def create_project(
    name: str,
    *,
    workspace: Directory,
    brief: Path | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Create a project, optionally using a portable product brief."""
    check_output(out, overwrite)

    async def create() -> ProjectFile:
        ws = Workspace.open(workspace)
        project_id = new_id("proj")
        scope = ws.scope(project_id)
        data = read_model(brief, Product) if brief is not None else Product()
        record = ProjectFile(id=project_id, org_id=scope.org_id, project_id=scope.project_id, name=name, product=data)
        return await ws.records("projects", ProjectFile).insert(scope, record)

    result = run_foreground(create())
    write_result(result, output, out, overwrite, summary=f"{result.id}  {result.name}")


@project_app.command("list")
def list_projects(*, workspace: Directory, output: OutputOption = Output.text) -> None:
    """List the project records saved in a workspace."""

    async def collect() -> list[ProjectFile]:
        ws = Workspace.open(workspace)
        repo = ws.records("projects", ProjectFile)
        projects: list[ProjectFile] = []
        # A directory can remain after an interrupted write. Count only its validated project record.
        for scope in await repo.project_scopes(OrgScope(org_id=ws.data.org_id)):
            record = await repo.get(scope, scope.project_id)
            if record is not None:
                projects.append(record)
        return projects

    result = run_foreground(collect())
    write_result(result, output, None, False, summary="\n".join(f"{item.id}  {item.name}" for item in result))


@project_app.command("show")
def show_project(
    workspace: Directory,
    project: ProjectId,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Read a project and its current product brief."""

    async def show() -> Project:
        return await read_project(Workspace.open(workspace), project)

    write_result(run_foreground(show()), output, out, overwrite)


@persona_app.command("add")
def add_persona(
    persona: Path,
    *,
    workspace: Directory,
    project: ProjectId,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Save a persona definition from a JSON or YAML file."""
    check_output(out, overwrite)

    async def add() -> Persona:
        ws = Workspace.open(workspace)
        scope = (await read_project(ws, project)).scope
        seed = read_model(persona, PersonaCreate)
        return await ws.records("personas", Persona).insert(scope, _new_persona(scope, seed))

    result = run_foreground(add())
    write_result(result, output, out, overwrite, summary=f"{result.id}  {result.name}")


@persona_app.command("suggest")
def suggest(
    *,
    brief: Path | None = None,
    workspace: Path | None = None,
    project: str | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Generate persona definitions from --brief or a workspace project."""
    check_output(out, overwrite)

    async def generate() -> list[BaseModel]:
        listed: list[str] = []
        ws = None
        if workspace is not None and project is not None and brief is None:
            ws = Workspace.open(workspace)
            product_project = await read_project(ws, project)
            # Filter suggestions against the saved roster only when a project has one.
            listed = [p.name for p in await ws.records("personas", Persona).list(product_project.scope)]
        elif brief is not None and workspace is None and project is None:
            product_project = portable_project(brief)
        else:
            raise ValueError("Supply --brief or use --workspace and --project together.")
        typer.echo("Generating persona suggestions…", err=True)
        llm = foreground_llm(ws, product_project.scope)
        try:
            results = await suggest_personas(llm, get_settings(), product_project, listed)
        finally:
            await llm.aclose()
        # Emit definitions a developer can pass directly to persona add or persona research.
        if not results:
            raise ValueError("No new personas were suggested.")
        return [PersonaCreate.model_validate(item.model_dump(exclude={"id", "reason"})) for item in results]

    write_result(run_foreground(generate()), output, out, overwrite)


@persona_app.command("research")
def research(
    *,
    persona: Path | None = None,
    persona_id: str | None = None,
    brief: Path | None = None,
    workspace: Path | None = None,
    project: str | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Research a saved persona or pass both a brief and persona definition."""
    check_output(out, overwrite)

    async def find() -> PersonaResearch:
        ws = Workspace.open(workspace) if workspace is not None else None
        # A saved persona is always looked up inside the selected project.
        if ws is not None and project is not None and persona_id is not None and persona is None and brief is None:
            target = await read_project(ws, project)
            role = await read_record(ws, target.scope, "personas", Persona, persona_id)
        elif ws is None and project is None and persona_id is None and persona is not None and brief is not None:
            target = portable_project(brief)
            role = _new_persona(target.scope, read_model(persona, PersonaCreate))
        else:
            raise ValueError("Pass --brief and --persona, or --workspace, --project and --persona-id.")
        # With both inputs resolved, hand off to the same research pipeline used by jobs.
        typer.echo("Researching the persona and checking sources…", err=True)
        llm = foreground_llm(ws, target.scope)
        try:
            result = await research_persona(llm, get_settings(), role, target)
        finally:
            await llm.aclose()
        # Only completed research is published in a foreground workspace.
        if result is None:
            raise ValueError("Research returned no claims to save.")
        if ws is not None:
            await ws.records("research", PersonaResearch).insert(target.scope, result)
        return result

    write_result(run_foreground(find()), output, out, overwrite)


async def _validate_seats(ws: Workspace, scope: ProjectScope, members: list[CommitteeMember]) -> None:
    # A local committee can only refer to saved local personas.
    for member in members:
        if member.persona_id is None:
            raise ValueError("Use a project persona ID for each committee member.")
        await read_record(ws, scope, "personas", Persona, member.persona_id)


@committee_app.command("edit")
def edit_committee(
    committee_id: str,
    definition: Path,
    *,
    workspace: Directory,
    project: ProjectId,
    output: OutputOption = Output.text,
) -> None:
    """Apply a portable partial edit to a saved committee."""

    async def edit() -> Committee:
        ws = Workspace.open(workspace)
        scope = (await read_project(ws, project)).scope
        current = await read_record(ws, scope, "committees", Committee, committee_id)

        async def check_members(members: list[CommitteeMember]) -> None:
            await _validate_seats(ws, scope, members)

        # Use the same patch model as the web app and guard the file replacement against concurrent edits.
        change = await committee_patch(read_model(definition, CommitteeEdit), validate_members=check_members)
        updated = Committee.model_validate(current.model_dump() | change.model_dump(exclude_unset=True))
        return await ws.records("committees", Committee).replace(scope, current, updated)

    result = run_foreground(edit())
    write_result(result, output, None, False, summary=f"{result.id}  {result.name}")


@committee_app.command("add")
def add_committee(
    committee: Path,
    *,
    workspace: Directory,
    project: ProjectId,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Save a committee definition using the project's persona IDs."""
    check_output(out, overwrite)

    async def add() -> Committee:
        ws = Workspace.open(workspace)
        scope = (await read_project(ws, project)).scope
        definition = read_model(committee, CommitteeCreate)
        await _validate_seats(ws, scope, definition.members)
        record = Committee.model_validate(
            {
                **definition.model_dump(),
                **scope_fields(scope),
                "id": new_id("com"),
                "created_by": "local",
            }
        )
        return await ws.records("committees", Committee).insert(scope, record)

    result = run_foreground(add())
    write_result(result, output, out, overwrite, summary=f"{result.id}  {result.name}")


@scorecard_app.command("template")
def template(
    template_name: CardTemplate = CardTemplate.first_impression,
    name: str = "First impression",
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Emit an editable fixed-template scorecard."""
    check_output(out, overwrite)
    card = CardContent(name=name, template=template_name, criteria=template_criteria(template_name))
    write_result(card, output, out, overwrite)


def _origin(card: CardContent) -> CardOrigin:
    if card.calibration is not None:
        return CardOrigin.described
    return CardOrigin.template if card.template else CardOrigin.blank


@scorecard_app.command("add")
def add_card(
    scorecard: Path,
    *,
    workspace: Directory,
    project: ProjectId,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Save a reusable scorecard revision in the local project."""
    check_output(out, overwrite)

    async def add() -> Scorecard:
        ws = Workspace.open(workspace)
        scope = (await read_project(ws, project)).scope
        card = read_model(scorecard, CardContent)
        record = Scorecard.model_validate(
            {
                **card.model_dump(),
                **scope_fields(scope),
                "id": new_id("card"),
                "lineage": new_id("scl"),
                "origin": _origin(card),
            }
        )
        return await ws.scorecards.insert(scope, record)

    result = run_foreground(add())
    write_result(result, output, out, overwrite, summary=f"{result.id}  {result.name}")


async def _evidence(url: str | None, pdf: Path | None, html: Path | None, viewport: Viewport) -> tuple[bytes, str]:
    if sum(value is not None for value in (url, pdf, html)) != 1:
        raise ValueError("Supply exactly one of --url, --pdf, or --html.")
    if pdf is not None:
        with pdf.open("rb") as handle:
            return handle.read(MAX_PDF_BYTES + 1), str(pdf)
    typer.echo("Capturing page evidence…", err=True)
    if html is not None:
        from personascore.sites.backend.local_preview import capture_html  # noqa: PLC0415  # PDF users need no browser.

        captured = await capture_html(html, viewport)
        source = str(html)
    elif url is not None:
        from personascore.sites.backend.browser import BrowserCapturer  # noqa: PLC0415  # PDF users need no browser.

        captured = await BrowserCapturer().capture(url, viewport)
        source = captured.final_url or url
    else:
        raise ValueError("Supply a source to capture.")
    if captured.pdf is None:
        raise ValueError(captured.detail or "Page capture did not produce a PDF.")
    return captured.pdf, source


def _summary(result: DocumentGrade, *, run_id: str | None = None) -> str:
    lines = [f"Run {run_id}" if run_id else result.source]
    for card in result.cards:
        if card.score is None:
            lines.append(f"{card.card.name}  {card.error}")
        else:
            lines.append(f"{card.card.name}  {card.score:g}/100  ({min(card.totals):g}-{max(card.totals):g})")
    return "\n".join(lines)


@score_app.command("run")
def score_run(
    *,
    scorecard: Annotated[list[Path] | None, typer.Option(help="JSON or YAML scorecard file, repeatable.")] = None,
    card: Annotated[list[str] | None, typer.Option(help="Saved revision ID, repeatable.")] = None,
    url: str | None = None,
    pdf: Path | None = None,
    html: Path | None = None,
    viewport: Viewport = Viewport.desktop,
    subject: Annotated[str | None, typer.Option(help="Stable page label for comparing local captures.")] = None,
    workspace: Path | None = None,
    project: str | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Score one source with one or more local or saved scorecards."""
    check_output(out, overwrite)

    async def score() -> DocumentGrade | SavedGrade:
        ws = Workspace.open(workspace) if workspace is not None else None
        if (ws is None) != (project is None):
            raise ValueError("Pass --workspace and --project together.")
        scope = (await read_project(ws, project)).scope if ws is not None and project is not None else None
        # Files and saved revisions can be mixed in a single scoring run.
        cards = [read_model(path, CardContent) for path in scorecard or []]
        for card_id in card or []:
            if ws is None or scope is None:
                raise ValueError("Saved cards require --workspace and --project.")
            revision = await ws.scorecards.get(scope, card_id)
            if revision is None:
                raise ValueError(f"Scorecard {card_id} was not found.")
            cards.append(revision)
        if not cards:
            raise ValueError("Select at least one --scorecard file or saved --card.")
        # Resolve the full selection before reading evidence or calling the provider.
        evidence, source = await _evidence(url, pdf, html, viewport)
        typer.echo("Grading evidence…", err=True)
        llm = foreground_llm(ws, scope) if ws is not None and scope is not None else LlmRun()
        try:
            report = await grade_document(
                llm,
                get_settings(),
                cards,
                pdf=evidence,
                source=source,
                subject=subject,
                viewport=viewport if pdf is None else None,
            )
        finally:
            await llm.aclose()
        if ws is None or scope is None:
            return report
        # Publish evidence first so a visible report always has its PDF.
        capture = ws.save_evidence(report.digest, evidence)
        run_id = new_id("run")
        saved = SavedGrade(
            id=run_id,
            org_id=scope.org_id,
            project_id=scope.project_id,
            report=report,
            evidence=str(capture.relative_to(ws.root)),
        )
        return await ws.records("runs", SavedGrade).insert(scope, saved)

    saved = run_foreground(score())
    report = saved.report if isinstance(saved, SavedGrade) else saved
    run_id = saved.id if isinstance(saved, SavedGrade) else None
    write_result(saved, output, out, overwrite, summary=_summary(report, run_id=run_id))
    if not any(item.score is not None for item in report.cards):
        raise typer.Exit(1)


@score_app.command("show")
def show_run(
    run: str,
    *,
    workspace: Directory,
    project: ProjectId,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Read a completed terminal run from the workspace."""

    async def show() -> SavedGrade:
        ws = Workspace.open(workspace)
        scope = (await read_project(ws, project)).scope
        saved = await ws.records("runs", SavedGrade).get(scope, run)
        if saved is None:
            raise ValueError(f"Run {run} was not found.")
        return saved

    result = run_foreground(show())
    write_result(result, output, out, overwrite, summary=_summary(result.report, run_id=result.id))


if __name__ == "__main__":
    app(prog_name="pscore")
