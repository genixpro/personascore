# pyright: strict
"""Product commands for pscore. The checkout's launcher selects this runtime for foreground operations."""

from __future__ import annotations

import asyncio
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer
from pydantic import BaseModel

from personascore.general.backend import terminal_authoring, terminal_improvement, terminal_writing
from personascore.general.backend.config import get_settings
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import get_files
from personascore.general.backend.store.committees import Committee, CommitteeMember
from personascore.general.backend.store.local_records import atomic_write
from personascore.general.backend.store.personas import Persona
from personascore.general.backend.store.projects import Product, Project
from personascore.general.backend.store.research import PersonaResearchReport
from personascore.general.backend.store.scorecards import CardContent, ScorecardRevision
from personascore.general.backend.store.scoring_evidence import ScoringEvidence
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
from personascore.general.backend.terminal_installation import Installation, InstalledProject, card_origin, open_project
from personascore.general.backend.terminal_io import (
    OutPath,
    Output,
    OutputOption,
    Overwrite,
    check_output,
    read_model,
    write_result,
)
from personascore.general.backend.terminal_submit import submit
from personascore.general.backend.terminal_views import register_views
from personascore.general.backend.terminal_workspace import PortableWorkspace
from personascore.ontology.backend.enums import CaptureOutcome, CardTemplate, Viewport
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.personas.backend import committees, personas
from personascore.personas.backend.committees import committee_patch
from personascore.personas.backend.parallel_research import ParallelSearchError
from personascore.personas.backend.research import research_persona, start_research
from personascore.personas.backend.schemas import CommitteeCreate, CommitteeEdit, PersonaCreate
from personascore.personas.backend.suggestions import start_suggestions, suggest_personas
from personascore.scorecards.backend.routes import get_run, list_runs
from personascore.scorecards.backend.runs import start_run
from personascore.scorecards.backend.schemas import ScoreRunDetailOut, ScoreRunOut
from personascore.scorecards.backend.templates import template_criteria
from personascore.scorecards.backend.terminal import (
    MAX_PDF_BYTES,
    SavedScoringReport,
    ScoringReport,
    grade_document,
    pdf_pages,
)
from personascore.sites.backend.capture import scoring_evidence_folder
from personascore.sites.backend.document_intake import close_quarantine, prepare_installed
from personascore.sites.backend.documents import ContainerOfficeRenderer, pdf_cover, prepare_document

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
app.add_typer(terminal_writing.format_app, name="content-format")
app.add_typer(terminal_improvement.app, name="improve")
register_views(persona_app, "personas", Persona)
register_views(persona_app, "research", PersonaResearchReport, list_name="research-list", show_name="research-show")
register_views(committee_app, "committees", Committee)


@app.command()
def doctor(
    worker: Annotated[bool, typer.Option("--worker/--api", help="Inspect worker or API capabilities.")] = True,
) -> None:
    """Show installation settings and feature requirements without contacting providers."""
    from personascore.general.backend.llm.features import feature_issues  # noqa: PLC0415

    settings = get_settings()
    typer.echo(f"Deployment: {settings.deployment_preset or 'existing settings'}")
    typer.echo(f"Billing: {settings.billing_mode}")
    typer.echo(
        f"Records: {settings.selected_record_store_backend}; artifacts: {settings.artifact_store_backend}; "
        f"tasks: {settings.task_queue_backend}"
    )
    typer.echo(f"Authentication: {settings.selected_auth_mode}")
    typer.echo(f"Capture: {'private service' if settings.capture_private_origin else 'installation settings'}")
    # Report only role identifiers. Endpoint URLs and secret values can contain credentials.
    typer.echo(f"Analysis: {settings.model_analysis}; extraction: {settings.model_extract}")
    typer.echo(f"Artwork: {settings.image_generation_model}; embeddings: {settings.model_embedding or 'preset default'}")
    typer.echo(f"Standard grading: {settings.standard_model}")
    remote_credentials = not worker and settings.deployment_preset not in ("local", "self-hosted")
    for name, issue in feature_issues(settings, verify_worker=worker).items():
        status = "check worker configuration" if remote_credentials else f"configure {issue}" if issue else "configured"
        typer.echo(f"{name}: {status}")


account_app = typer.Typer(help="Manage operator-provisioned local accounts.")
app.add_typer(account_app, name="account")


def _password_command(email: str, *, reset: bool) -> None:
    from personascore.general.backend.tenancy.account_cli import change_password  # noqa: PLC0415

    password = typer.prompt("Password", hide_input=True, confirmation_prompt=True)
    run_foreground(change_password(email, password, reset=reset))


@account_app.command("create")
def create_account(email: str) -> None:
    """Create an operator-verified account using a hidden password prompt."""
    _password_command(email, reset=False)


@account_app.command("reset")
def reset_account(email: str) -> None:
    """Replace a password and revoke every existing session for the account."""
    _password_command(email, reset=True)


def _new_persona(scope: ProjectScope, seed: PersonaCreate) -> Persona:
    """Apply workspace ownership to a portable persona definition."""
    return Persona.model_validate({"id": new_id("per"), "created_by": "local", **scope_fields(scope), **seed.model_dump()})


@workspace_app.command("init")
def initialize(directory: Annotated[Path, typer.Argument()] = Path.cwd()) -> None:
    """Initialize a workspace inside DIRECTORY."""
    try:
        ws = PortableWorkspace.open(directory, create=True)
    except (OSError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Workspace ready in {ws.root}")


@project_app.command("create")
def create_project(
    name: str,
    *,
    workspace: Directory = None,
    product_file: Path | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Create a project, optionally using a portable product definition."""
    check_output(out, overwrite)

    async def create() -> Project | ProjectFile:
        data = read_model(product_file, Product) if product_file is not None else Product()
        if workspace is None:
            return await (await Installation.open()).create(name, data)
        # Portable project records carry their project ID as both scope and identity.
        ws = PortableWorkspace.open(workspace)
        project_id = new_id("proj")
        scope = ws.scope(project_id)
        record = ProjectFile(
            id=project_id, workspace_id=scope.workspace_id, project_id=scope.project_id, name=name, product=data
        )
        return await ws.records("projects", ProjectFile).insert(scope, record)

    result = run_foreground(create())
    write_result(result, output, out, overwrite, summary=f"{result.id}  {result.name}")


@project_app.command("list")
def list_projects(*, workspace: Directory = None, output: OutputOption = Output.text) -> None:
    """List the project records saved in a workspace."""

    async def collect() -> list[ProjectFile] | list[Project]:
        if workspace is None:
            return await (await Installation.open()).projects()
        ws = PortableWorkspace.open(workspace)
        repo = ws.records("projects", ProjectFile)
        projects: list[ProjectFile] = []
        # A directory can remain after an interrupted write. Count only its validated project record.
        for scope in await repo.project_scopes(WorkspaceScope(workspace_id=ws.data.workspace_id)):
            record = await repo.get(scope, scope.project_id)
            if record is not None:
                projects.append(record)
        return projects

    result = run_foreground(collect())
    write_result(result, output, None, False, summary="\n".join(f"{item.id}  {item.name}" for item in result))


@project_app.command("show")
def show_project(
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Read a project and its current product definition."""

    async def show() -> Project:
        return await read_project(await open_project(workspace, project), project)

    write_result(run_foreground(show()), output, out, overwrite)


@persona_app.command("add")
def add_persona(
    persona: Path,
    *,
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Save a persona definition from a JSON or YAML file."""
    check_output(out, overwrite)

    async def add() -> Persona:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        seed = read_model(persona, PersonaCreate)
        if isinstance(ws, InstalledProject):
            return await personas.add_persona(ws.store, get_settings(), scope, ws.user.user_id, seed)
        return await ws.records("personas", Persona).insert(scope, _new_persona(scope, seed))

    result = run_foreground(add())
    write_result(result, output, out, overwrite, summary=f"{result.id}  {result.name}")


@persona_app.command("suggest")
def suggest(
    *,
    product_file: Path | None = None,
    workspace: Directory = None,
    project: str | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Generate persona definitions from --product-file or a workspace project."""
    check_output(out, overwrite)

    async def generate() -> list[BaseModel]:
        listed: list[str] = []
        ws = None
        if project is not None and product_file is None:
            ws = await open_project(workspace, project)
            product_project = await read_project(ws, project)
            # Filter suggestions against the saved roster only when a project has one.
            listed = [p.name for p in await ws.records("personas", Persona).list(product_project.scope)]
        elif product_file is not None and workspace is None and project is None:
            product_project = portable_project(product_file)
        else:
            raise ValueError("Supply --product-file or select a saved --project.")
        typer.echo("Generating persona suggestions…", err=True)
        if isinstance(ws, InstalledProject):
            job = await start_suggestions(ws.store, get_settings(), product_project, ws.user.user_id)
            await ws.wait(job)
            # Return only the proposal this invocation requested, even if another job completes concurrently.
            saved = await ws.store.persona_suggestion_sets.latest(product_project.scope)
            results = saved.suggestions if saved and saved.job_id == job.id else []
        else:
            llm = foreground_llm(ws, product_project.scope)
            try:
                results = await suggest_personas(llm, get_settings(), product_project, listed)
            finally:
                await llm.aclose()
        # Emit definitions a developer can pass directly to persona add or persona research.
        if not results:
            raise ValueError("No new personas were suggested.")
        return [
            PersonaCreate(
                name=item.name,
                segment=item.segment,
                description=item.description,
                buying_role=item.buying_role,
                default_committee_weight=item.weight,
            )
            for item in results
        ]

    write_result(run_foreground(generate()), output, out, overwrite)


@persona_app.command("research")
def research(
    *,
    persona: Path | None = None,
    persona_id: str | None = None,
    product_file: Path | None = None,
    workspace: Directory = None,
    project: str | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Research a saved persona or pass both a product definition and persona definition."""
    check_output(out, overwrite)

    async def find() -> PersonaResearchReport:
        ws = await open_project(workspace, project) if project is not None else None
        if workspace is not None and project is None:
            raise ValueError("Pass --project when selecting a workspace.")
        # A saved persona is always looked up inside the selected project.
        if ws is not None and project is not None and persona_id is not None and persona is None and product_file is None:
            target = await read_project(ws, project)
            role = await read_record(ws, target.scope, "personas", Persona, persona_id)
        elif ws is None and project is None and persona_id is None and persona is not None and product_file is not None:
            target = portable_project(product_file)
            role = _new_persona(target.scope, read_model(persona, PersonaCreate))
        else:
            raise ValueError("Pass --product-file and --persona, or --project and --persona-id.")
        # A shared project uses its ordinary quota, billing reservation and worker.
        if isinstance(ws, InstalledProject):
            job = await start_research(ws.store, get_settings(), role, ws.user.user_id)
            await ws.wait(job)
            result = await ws.store.research.latest_for(target.scope, role.id)
            if result is None or result.job_id != job.id:
                raise ValueError("The research job finished without a saved report.")
            return result
        # With both inputs resolved, hand off to the same research pipeline used by jobs.
        typer.echo("Researching the persona and checking sources…", err=True)
        llm = foreground_llm(ws, target.scope)
        try:
            result = await research_persona(llm, get_settings(), role, target)
        except ParallelSearchError as error:
            raise ValueError(str(error)) from None
        finally:
            await llm.aclose()
        # Only completed research is published in a foreground workspace.
        if result is None:
            raise ValueError("Research returned no claims to save.")
        if ws is not None:
            await ws.records("research", PersonaResearchReport).insert(target.scope, result)
        return result

    write_result(run_foreground(find()), output, out, overwrite)


async def _validate_seats(
    ws: PortableWorkspace | InstalledProject, scope: ProjectScope, members: list[CommitteeMember]
) -> None:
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
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
) -> None:
    """Apply a portable partial edit to a saved committee."""

    async def edit() -> Committee:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            edited = await committees.edit_committee(ws.store, scope, committee_id, read_model(definition, CommitteeEdit))
            if edited is None:
                raise ValueError("That committee was not found.")
            return edited
        # A portable folder has no directory registry and can only resolve its own project members.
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
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Save a committee definition using the project's persona IDs."""
    check_output(out, overwrite)

    async def add() -> Committee:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        definition = read_model(committee, CommitteeCreate)
        if isinstance(ws, InstalledProject):
            return await committees.add_committee(ws.store, scope, ws.user.user_id, definition)
        # Validate every referenced persona before creating a portable committee.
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


@scorecard_app.command("add")
def add_card(
    scorecard: Path,
    *,
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Save a reusable scorecard revision in the local project."""
    check_output(out, overwrite)

    async def add() -> ScorecardRevision:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        card = read_model(scorecard, CardContent)
        if isinstance(ws, InstalledProject):
            return await ws.publish_card(card)
        # Historical portable libraries use opaque revision IDs from the local workspace.
        record = ScorecardRevision.model_validate(
            {
                **card.model_dump(),
                **scope_fields(scope),
                "id": new_id("card"),
                "scorecard_id": new_id("scl"),
                "origin": card_origin(card),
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


def _summary(result: ScoringReport, *, run_id: str | None = None) -> str:
    lines = [f"Run {run_id}" if run_id else result.source]
    for evaluation in result.evaluations:
        name = evaluation.scorecard.name
        if evaluation.score is None:
            lines.append(f"{name}  {evaluation.error}")
        else:
            low, high = min(evaluation.sample_scores), max(evaluation.sample_scores)
            lines.append(f"{name}  {evaluation.score:g}/100  ({low:g}-{high:g})")
    return "\n".join(lines)


async def _score_installed(
    ws: InstalledProject,
    cards: list[CardContent],
    evidence: bytes,
    source: str,
    viewport: Viewport,
    *,
    comparison_label: str | None,
    local: bool,
    judge: str | None = None,
) -> ScoreRunDetailOut:
    """Pin the evidence before starting the ordinary scoring job and wallet lifecycle."""
    pages = pdf_pages(evidence)
    scope = ws.project.scope
    evidence_id = new_id("evd")
    key = scoring_evidence_folder(scope, evidence_id) + f"{viewport}.pdf"
    await get_files().put_bytes(key, evidence, "application/pdf")
    cover_key = scoring_evidence_folder(scope, evidence_id) + "cover.webp"
    await get_files().put_bytes(cover_key, await asyncio.to_thread(pdf_cover, evidence), "image/webp")
    # A saved local comparison_label must be safe to link and must never expose the operator's filesystem path.
    label = comparison_label or source
    page = f"https://local.invalid/{sha256(label.encode()).hexdigest()}" if local or comparison_label else source
    capture = ScoringEvidence(
        id=evidence_id,
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        url=page,
        viewport=viewport,
        outcome=CaptureOutcome.ok,
        pdf_path=key,
        cover_path=cover_key,
        pdf_sha256=sha256(evidence).hexdigest(),
        page_count=pages,
    )
    await ws.store.scoring_evidence.insert(scope, capture)
    await ws.store.events.append(scope.project_id, ["scoring_evidence"])
    return await _grade_installed(ws, cards, capture, judge)


async def _grade_installed(
    ws: InstalledProject, cards: list[CardContent], capture: ScoringEvidence, judge: str | None = None
) -> ScoreRunDetailOut:
    """Use the installation's ordinary billing, history and grading lifecycle."""
    pinned = [
        card if isinstance(card, ScorecardRevision) else await ws.publish_card(card, reuse_import=True) for card in cards
    ]
    run, job = await start_run(
        ws.store,
        get_settings(),
        ws.project,
        ws.user.user_id,
        None,
        scorecard_revision_ids=[c.id for c in pinned],
        judge_id=judge,
        capture=capture if not capture.document_id else None,
        document_id=capture.document_id,
    )
    typer.echo(f"Grading evidence for {run.id}…", err=True)
    await ws.wait(job)
    return await get_run(run.id, ws.project, ws.store)


@score_app.command("list")
def list_scores(
    *,
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """List scoring history from the selected installation or portable directory."""

    async def fetch() -> list[ScoreRunOut] | list[SavedScoringReport]:
        ws = await open_project(workspace, project)
        if isinstance(ws, InstalledProject):
            return await list_runs(ws.project, ws.store, None)
        scope = (await read_project(ws, project)).scope
        return await ws.records("runs", SavedScoringReport).list(scope)

    write_result(run_foreground(fetch()), output, out, overwrite)


score_app.command("submit")(submit)


async def _cards_for_run(
    ws: PortableWorkspace | InstalledProject | None,
    scope: ProjectScope | None,
    scorecard: list[Path] | None,
    card: list[str] | None,
) -> list[CardContent]:
    # Files and saved revisions can be mixed in a single scoring run.
    cards = [read_model(path, CardContent) for path in scorecard or []]
    for card_id in card or []:
        if ws is None or scope is None:
            raise ValueError("Saved cards require --project.")
        # Keep each saved selection pinned to a project-owned revision.
        revision = await ws.scorecards.get(scope, card_id)
        if revision is None:
            raise ValueError(f"Scorecard {card_id} was not found.")
        cards.append(revision)
    if not cards:
        raise ValueError("Select at least one --scorecard-file file or saved --scorecard-revision.")
    return cards


@score_app.command("run")
def score_run(
    *,
    judge: Annotated[str | None, typer.Option(help="Workspace Judge ID for an installed project.")] = None,
    scorecard_file: Annotated[list[Path] | None, typer.Option(help="JSON or YAML scorecard file, repeatable.")] = None,
    scorecard_revision: Annotated[list[str] | None, typer.Option(help="Saved revision ID, repeatable.")] = None,
    url: str | None = None,
    file: Annotated[Path | None, typer.Option(help="Native document, slide deck, spreadsheet, text or image.")] = None,
    pdf: Path | None = None,
    html: Path | None = None,
    viewport: Viewport = Viewport.desktop,
    comparison_label: Annotated[str | None, typer.Option(help="Stable page label for comparing local captures.")] = None,
    workspace: Directory = None,
    project: str | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Score one source with one or more local or saved scorecards."""
    check_output(out, overwrite)

    async def score() -> ScoringReport | SavedScoringReport | ScoreRunDetailOut:
        ws = await open_project(workspace, project) if project is not None else None
        if judge and not isinstance(ws, InstalledProject):
            raise ValueError("Select an installed project to use a workspace Judge.")
        if workspace is not None and project is None:
            raise ValueError("Pass --project when selecting a workspace.")
        scope = (await read_project(ws, project)).scope if ws is not None and project is not None else None
        cards = await _cards_for_run(ws, scope, scorecard_file, scorecard_revision)
        # Resolve the full selection before reading evidence or calling the provider.
        if file is not None and any(value is not None for value in (url, pdf, html)):
            raise ValueError("Choose exactly one source.")
        if isinstance(ws, InstalledProject) and file is not None:
            # The standalone CLI owns its staging client and event loop.
            try:
                capture = await prepare_installed(file, ws.project.scope, ws.store)
            finally:
                await close_quarantine()
            return await _grade_installed(ws, cards, capture, judge)
        native = await asyncio.to_thread(prepare_document, file, ContainerOfficeRenderer()) if file is not None else None
        evidence, source = (native.pdf, str(file)) if native else await _evidence(url, pdf, html, viewport)
        if isinstance(ws, InstalledProject):
            return await _score_installed(
                ws, cards, evidence, source, viewport, comparison_label=comparison_label, local=url is None, judge=judge
            )
        # Portable workspaces can grade offline without the shared installation.
        typer.echo("Grading evidence…", err=True)
        llm = foreground_llm(ws, scope) if ws is not None and scope is not None else LlmRun()
        try:
            report = await grade_document(
                llm,
                get_settings(),
                cards,
                pdf=evidence,
                source=source,
                comparison_label=comparison_label,
                viewport=viewport if pdf is None and file is None else None,
            )
        finally:
            await llm.aclose()
        if ws is None or scope is None:
            return report
        # Publish evidence first so a visible report always has its PDF.
        capture = ws.save_evidence(report.digest, evidence)
        run_id = new_id("run")
        original = cover = None
        if native and file:
            original = str(
                ws.save_evidence(native.original_digest, native.original, ".original" + file.suffix.lower()).relative_to(
                    ws.root
                )
            )
        thumbnail = native.cover if native else await asyncio.to_thread(pdf_cover, evidence)
        cover = str(ws.save_evidence(report.digest, thumbnail, ".webp").relative_to(ws.root))
        # Only publish the history record once all its artifacts exist.
        saved = SavedScoringReport(
            original=original,
            cover=cover,
            id=run_id,
            workspace_id=scope.workspace_id,
            project_id=scope.project_id,
            report=report,
            evidence=str(capture.relative_to(ws.root)),
        )
        return await ws.records("runs", SavedScoringReport).insert(scope, saved)

    # Installation mode reports the job, its captured evidence, and each saved evaluation.
    saved = run_foreground(score())
    if isinstance(saved, ScoreRunDetailOut):
        write_result(saved, output, out, overwrite)
        return
    report = saved.report if isinstance(saved, SavedScoringReport) else saved
    run_id = saved.id if isinstance(saved, SavedScoringReport) else None
    write_result(saved, output, out, overwrite, summary=_summary(report, run_id=run_id))
    if not any(evaluation.score is not None for evaluation in report.evaluations):
        raise typer.Exit(1)


@score_app.command("show")
def show_run(
    run: str,
    *,
    project: ProjectId,
    workspace: Directory = None,
    evidence_out: Annotated[Path | None, typer.Option(help="Export the captured PDF.")] = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Read a scoring run and optionally export its evidence."""
    check_output(evidence_out, overwrite)
    check_output(out, overwrite)
    if out and evidence_out and out.resolve() == evidence_out.resolve():
        raise typer.BadParameter("Use different destinations for the report and evidence.")

    async def show() -> SavedScoringReport | ScoreRunDetailOut:
        ws = await open_project(workspace, project)
        if isinstance(ws, InstalledProject):
            detail = await get_run(run, ws.project, ws.store)
            # Resolve the artifact through this scoped run; the CLI never takes a storage key as input.
            if evidence_out:
                capture = (
                    await ws.store.scoring_evidence.get(ws.project.scope, detail.evidence.id) if detail.evidence else None
                )
                if capture is None or capture.pdf_path is None:
                    raise ValueError("This run has no PDF evidence.")
                atomic_write(evidence_out, await get_files().get_bytes(capture.pdf_path), overwrite=overwrite)
            return detail
        scope = (await read_project(ws, project)).scope
        saved = await ws.records("runs", SavedScoringReport).get(scope, run)
        if saved is None:
            raise ValueError(f"Run {run} was not found.")
        # Portable records can be edited by hand. Verify the location and hash before reading a file out.
        if evidence_out:
            atomic_write(evidence_out, ws.read_evidence(saved.evidence, saved.report.digest), overwrite=overwrite)
        return saved

    result = run_foreground(show())
    summary = _summary(result.report, run_id=result.id) if isinstance(result, SavedScoringReport) else None
    write_result(result, output, out, overwrite, summary=summary)


if __name__ == "__main__":
    app(prog_name="pscore")
