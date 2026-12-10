# pyright: strict
"""Shared terminal command context and foreground execution."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer
import yaml
from fastapi import HTTPException
from pydantic import Field

from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import close_clients
from personascore.general.backend.store.projects import Product, Project
from personascore.general.backend.store.scoped import ProjectDocument
from personascore.general.backend.store.wallet import BillingConflictError
from personascore.general.backend.terminal_installation import InstalledProject
from personascore.general.backend.terminal_io import read_model
from personascore.general.backend.work.jobs import JobRefusedError
from personascore.improvements.backend.writing import ImprovementRefusedError
from personascore.personas.backend.committees import CommitteeCapReachedError, CommitteeRefusedError
from personascore.personas.backend.personas import PersonaCapReachedError
from personascore.personas.backend.research import ResearchRefusedError
from personascore.scorecards.backend.runs import RunRefusedError

if TYPE_CHECKING:
    from personascore.general.backend.terminal_workspace import PortableWorkspace
    from personascore.ontology.backend.scope import ProjectScope


Directory = Annotated[
    Path | None, typer.Option("--workspace-dir", help="Portable workspace directory. Defaults to installation data.")
]
ProjectId = Annotated[str, typer.Option("--project", help="Project ID within the selected workspace.")]


class ProjectFile(ProjectDocument):
    """A saved project and its current brief."""

    name: str = Field(min_length=1, description="Project display name.")
    product: Product = Field(description="Current product brief.")


def run_foreground[T](action: Coroutine[object, object, T]) -> T:
    """Own the foreground event loop and report actionable errors on stderr."""

    async def execute() -> T:
        try:
            return await action
        finally:
            await close_clients()

    try:
        return asyncio.run(execute())
    except HTTPException as error:
        typer.echo(error.detail, err=True)
        raise typer.Exit(1) from None
    # Domain services signal limits with distinct exceptions that have no user-facing message.
    except (PersonaCapReachedError, CommitteeCapReachedError) as error:
        typer.echo(
            f"The project has reached its {'persona' if isinstance(error, PersonaCapReachedError) else 'committee'} limit.",
            err=True,
        )
        raise typer.Exit(1) from None
    except (
        ValueError,
        OSError,
        ModelUnavailable,
        yaml.YAMLError,
        BillingConflictError,
        CommitteeRefusedError,
        ResearchRefusedError,
        RunRefusedError,
        JobRefusedError,
        ImprovementRefusedError,
    ) as error:
        typer.echo(str(error) or type(error).__name__, err=True)
        raise typer.Exit(1) from None
    except KeyboardInterrupt:
        typer.echo("Interrupted.", err=True)
        raise typer.Exit(130) from None


async def read_project(ws: PortableWorkspace | InstalledProject, project_id: str) -> Project:
    """Load a workspace project as the shared engine's project model."""
    if isinstance(ws, InstalledProject):
        return ws.project
    scope = ws.scope(project_id)
    saved = await ws.records("projects", ProjectFile).get(scope, project_id)
    if saved is None:
        raise ValueError(f"Project {project_id} was not found.")
    return Project(
        id=saved.id,
        workspace_id=scope.workspace_id,
        name=saved.name,
        product=saved.product,
        created_by="local",
        created_at=saved.created_at,
    )


def scope_fields(scope: ProjectScope) -> dict[str, str]:
    """Copy the immutable scope into the fields of a new document."""
    return {"workspace_id": scope.workspace_id, "project_id": scope.project_id}


def foreground_llm(workspace: PortableWorkspace | InstalledProject | None, scope: ProjectScope) -> LlmRun:
    """Attach the workspace usage ledger when the operation has persistent state."""
    return LlmRun(
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        record_call=workspace.record_call if workspace else None,
    )


async def read_record[M: ProjectDocument](
    ws: PortableWorkspace | InstalledProject, scope: ProjectScope, collection: str, model: type[M], key: str
) -> M:
    """Resolve one record in the selected project, with a readable error for missing IDs."""
    record = await ws.records(collection, model).get(scope, key)
    if record is None:
        raise ValueError(f"No {collection} record with ID {key} in this project.")
    return record


def portable_project(product_file: Path) -> Project:
    """Make the scoped project input for a one-off command without writing any workspace files."""
    return Project(
        id="proj_local",
        workspace_id="workspace_local",
        name="Local product",
        created_by="local",
        product=read_model(product_file, Product),
    )
