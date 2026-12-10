# pyright: strict
"""Expose content format checks and the shared optimizer in the terminal."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from pydantic import JsonValue, RootModel

from personascore.general.backend.config import get_settings
from personascore.general.backend.store.formats import ContentFormat, FormatContent
from personascore.general.backend.store.scorecards import CardContent, Scorecard
from personascore.general.backend.terminal_authoring import TerminalProgress
from personascore.general.backend.terminal_context import (
    Directory,
    ProjectId,
    foreground_llm,
    portable_project,
    read_project,
    read_record,
    run_foreground,
    scope_fields,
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
from personascore.general.backend.terminal_views import register_views
from personascore.ontology.backend.enums import CardOrigin, OptimizationSize
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.stored import now
from personascore.optimizer.backend.content import check_content
from personascore.optimizer.backend.foreground import OptimizationReport, optimize_foreground
from personascore.optimizer.backend.routes import get_optimization, replace_format
from personascore.optimizer.backend.routes import save_format as save_installed_format
from personascore.optimizer.backend.runs import OptimizationRequest, start_optimization
from personascore.optimizer.backend.schemas import FormatOut, OptimizationDetailOut
from personascore.optimizer.backend.templates import TEMPLATES, template

format_app = typer.Typer(no_args_is_help=True, help="Create and validate content formats.")
optimize_app = typer.Typer(no_args_is_help=True, help="Write and judge improved content in the foreground.")

ContentFile = RootModel[dict[str, JsonValue]]


@format_app.command("templates")
def list_templates(output: OutputOption = Output.text) -> None:
    """List supported format templates."""
    write_result(TEMPLATES, output, None, False, summary="\n".join(f"{item.id}  {item.name}" for item in TEMPLATES))


@format_app.command("template")
def export_template(
    name: str,
    *,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Export a built-in content format as an editable definition."""
    check_output(out, overwrite)
    found = template(name)
    if found is None:
        raise typer.BadParameter("Unknown format template. Run pscore content-format templates.", param_hint="name")
    write_result(FormatContent.model_validate(found.model_dump()), output, out, overwrite)


@format_app.command("check")
def check_format(
    definition: Path,
    content: Path,
    *,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Validate content against a format and emit the normalized result."""

    async def check() -> ContentFile:
        fmt = read_model(definition, FormatContent)
        normalized, issues = check_content(fmt.fields, read_model(content, ContentFile).root)
        if issues:
            raise ValueError("\n".join(issues))
        return ContentFile(normalized)

    check_output(out, overwrite)
    write_result(run_foreground(check()), output, out, overwrite)


@format_app.command("save")
def save_format(
    file: Path,
    *,
    workspace: Directory = None,
    project: ProjectId,
    replace: str | None = None,
    output: OutputOption = Output.text,
) -> None:
    """Save a format definition, or explicitly replace a saved one."""

    async def save() -> ContentFormat | FormatOut:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        content = read_model(file, FormatContent)
        if isinstance(ws, InstalledProject):
            if replace is None:
                return await save_installed_format(content, ws.project, ws.user, ws.store)
            return await replace_format(replace, content, ws.project, ws.store)
        repo = ws.records("formats", ContentFormat)
        # Creating a format picks a new identity. Editing uses a guarded replacement.
        if replace is None:
            definition = ContentFormat(
                id=new_id("fmt"),
                org_id=scope.org_id,
                project_id=scope.project_id,
                created_by="local",
                **content.model_dump(),
            )
            return await repo.insert(scope, definition)
        current = await read_record(ws, scope, "formats", ContentFormat, replace)
        updated = ContentFormat.model_validate({**current.model_dump(), **content.model_dump(), "updated_at": now()})
        return await repo.replace(scope, current, updated)

    result = run_foreground(save())
    write_result(result, output, None, False, summary=f"{result.id}  {result.name}")


register_views(format_app, "formats", ContentFormat)


@optimize_app.command("run")
def run(
    name: str,
    *,
    definition: Annotated[Path | None, typer.Option("--format")] = None,
    format_id: str | None = None,
    scorecard: Annotated[list[Path] | None, typer.Option(help="Portable scorecard definition, repeatable.")] = None,
    card: Annotated[list[str] | None, typer.Option(help="Saved scorecard revision, repeatable.")] = None,
    brief: Path | None = None,
    starting: Path | None = None,
    goal: str = "",
    size: OptimizationSize = OptimizationSize.standard,
    workspace: Path | None = None,
    project: str | None = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Write and rank candidates for a content format and one or more scorecards."""
    check_output(out, overwrite)

    async def optimize() -> OptimizationReport | OptimizationDetailOut:
        ws = await open_project(workspace, project) if project is not None else None
        if workspace is not None and project is None:
            raise ValueError("Pass --project when selecting a workspace.")
        # A stored optimization binds its inputs and billing to the selected project.
        if ws is not None and project is not None and brief is None:
            target = await read_project(ws, project)
        elif brief is not None and ws is None and project is None and not card:
            target = portable_project(brief)
        else:
            raise ValueError("Pass --brief and a --scorecard file, or select a saved --project.")
        scope = target.scope
        # Pin every rubric as a revision for scoring and include it in the final report.
        selected = [
            Scorecard.model_validate(
                {
                    **read_model(path, CardContent).model_dump(),
                    **scope_fields(scope),
                    "id": new_id("card"),
                    "lineage": new_id("scl"),
                    "origin": CardOrigin.blank,
                }
            )
            for path in scorecard or []
        ]
        if isinstance(ws, InstalledProject):
            selected = [await ws.publish_card(item.content(), reuse_import=True) for item in selected]
        if ws is not None:
            selected.extend([await read_record(ws, scope, "scorecards", Scorecard, key) for key in card or []])
        if definition is not None and format_id is None:
            fmt = read_model(definition, FormatContent)
        elif ws is not None and format_id is not None and definition is None:
            fmt = await read_record(ws, scope, "formats", ContentFormat, format_id)
        else:
            raise ValueError("Pass --format or a saved --format-id.")
        # Validate the full selection and starting copy before starting an invocation.
        request = OptimizationRequest(
            request_id=new_id("request"),
            name=name,
            goal=goal,
            format=fmt,
            scorecard_ids=[item.id for item in selected],
            size=size,
            starting=read_model(starting, ContentFile).root if starting is not None else None,
        )
        if isinstance(ws, InstalledProject):
            opt, job = await start_optimization(ws.store, get_settings(), target, ws.user.uid, request)
            await ws.wait(job)
            return await get_optimization(opt.id, target, ws.store)
        # Model calls execute in the foreground and use the operator's provider account.
        llm = foreground_llm(ws, scope)
        try:
            result = await optimize_foreground(llm, get_settings(), target, selected, request, progress=TerminalProgress())
        finally:
            await llm.aclose()
        if ws is not None:
            await ws.records("optimizations", OptimizationReport).insert(scope, result)
        return result

    result = run_foreground(optimize())
    best = result.plan.best_score if isinstance(result, OptimizationReport) else result.best_score
    write_result(result, output, out, overwrite, summary=f"{result.id}  {best}/100")


@optimize_app.command("show")
def show(
    optimization: str,
    *,
    project: ProjectId,
    workspace: Directory = None,
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Read a completed foreground optimization with its candidates."""

    async def read() -> OptimizationReport | OptimizationDetailOut:
        ws = await open_project(workspace, project)
        scope = (await read_project(ws, project)).scope
        if isinstance(ws, InstalledProject):
            return await get_optimization(optimization, ws.project, ws.store)
        return await read_record(ws, scope, "optimizations", OptimizationReport, optimization)

    write_result(run_foreground(read()), output, out, overwrite)
