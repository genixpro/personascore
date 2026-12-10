# pyright: strict
"""Tenant scopes: the organization, and the project inside it, that a piece of work may read and write.

Every tenant document carries `org_id`, and everything inside a project carries `project_id` too. Repository
methods take a scope as their first argument and filter by it, so a query cannot reach another tenant's data by
forgetting a filter. A scope is only ever built by the tenancy dependencies, after they have checked the caller's
membership, or by a background job from the scope stored on the job when it was queued.
"""

from __future__ import annotations

from dataclasses import dataclass

from personascore.ontology.backend.ids import OrgId, ProjectId


@dataclass(frozen=True)
class OrgScope:
    """One organization: what a caller who is a member of it may work in."""

    org_id: OrgId

    def filter(self) -> dict[str, str]:
        """The MongoDB filter that limits a query to this organization."""
        return {"org_id": self.org_id}


@dataclass(frozen=True)
class ProjectScope:
    """One project of one organization: the scope of everything a project holds."""

    org_id: OrgId
    project_id: ProjectId

    def filter(self) -> dict[str, str]:
        """The MongoDB filter that limits a query to this project.

        Both ids, not the project's alone: a document written under the wrong organization then matches nothing
        instead of leaking.
        """
        return {"org_id": self.org_id, "project_id": self.project_id}

    @property
    def org(self) -> OrgScope:
        """The scope of the project's organization."""
        return OrgScope(self.org_id)
