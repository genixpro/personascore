# pyright: strict
"""Read scoped workspace records through consistent CLI commands."""

from __future__ import annotations

from typing import TYPE_CHECKING

from personascore.general.backend.terminal_context import Directory, ProjectId, read_project, read_record, run_foreground
from personascore.general.backend.terminal_installation import open_project
from personascore.general.backend.terminal_io import OutPath, Output, OutputOption, Overwrite, write_result

if TYPE_CHECKING:
    import typer

    from personascore.general.backend.store.scoped import ProjectDocument


def register_views[M: ProjectDocument](
    app: typer.Typer, collection: str, model: type[M], *, list_name: str = "list", show_name: str | None = "show"
) -> None:
    """Provide a project-scoped list and individual read for a record collection."""

    def listing(
        *,
        workspace: Directory = None,
        project: ProjectId,
        output: OutputOption = Output.text,
        out: OutPath = None,
        overwrite: Overwrite = False,
    ) -> None:
        async def fetch() -> list[M]:
            ws = await open_project(workspace, project)
            scope = (await read_project(ws, project)).scope
            return await ws.records(collection, model).list(scope)

        write_result(run_foreground(fetch()), output, out, overwrite)

    # Both actions use the same explicit project scope as the write commands.
    def show(
        identifier: str,
        *,
        workspace: Directory = None,
        project: ProjectId,
        output: OutputOption = Output.text,
        out: OutPath = None,
        overwrite: Overwrite = False,
    ) -> None:
        async def fetch() -> M:
            ws = await open_project(workspace, project)
            scope = (await read_project(ws, project)).scope
            return await read_record(ws, scope, collection, model, identifier)

        write_result(run_foreground(fetch()), output, out, overwrite)

    app.command(list_name, help=f"List saved records in {collection}.")(listing)
    if show_name is not None:
        app.command(show_name, help=f"Read one saved record in {collection} by ID.")(show)
