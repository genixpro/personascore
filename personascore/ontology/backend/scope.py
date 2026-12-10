# pyright: strict
"""Tenant scopes: the workspace, and the project inside it, that a piece of work may read and write.

Every tenant document carries `workspace_id`, and everything inside a project carries `project_id` too. Repository
methods take a scope as their first argument and filter by it, so a query cannot reach another tenant's data by
forgetting a filter. A scope is only ever built by the tenancy dependencies, after they have checked the caller's
membership, or by a background job from the scope stored on the job when it was queued.
"""

from __future__ import annotations

from dataclasses import dataclass

from personascore.ontology.backend.ids import ProjectId, WorkspaceId


@dataclass(frozen=True)
class WorkspaceScope:
    """One workspace: what a caller who is a member of it may work in."""

    workspace_id: WorkspaceId

    def filter(self) -> dict[str, str]:
        """The MongoDB filter that limits a query to this workspace."""
        return {"workspace_id": self.workspace_id}


@dataclass(frozen=True)
class ProjectScope:
    """One project of one workspace: the scope of everything a project holds."""

    workspace_id: WorkspaceId
    project_id: ProjectId

    def filter(self) -> dict[str, str]:
        """The MongoDB filter that limits a query to this project.

        Both ids, not the project's alone: a document written under the wrong workspace then matches nothing
        instead of leaking.
        """
        return {"workspace_id": self.workspace_id, "project_id": self.project_id}

    @property
    def workspace(self) -> WorkspaceScope:
        """The scope of the project's workspace."""
        return WorkspaceScope(self.workspace_id)
