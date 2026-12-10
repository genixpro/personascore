# pyright: strict
"""Storage interfaces shared by adapters and application services."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from personascore.ontology.backend.scope import ProjectScope
    from personascore.ontology.backend.stored import StoredModel


class ProjectRecords[M: StoredModel](ABC):
    """The basic contract for validated documents within a project."""

    @abstractmethod
    async def get(self, scope: ProjectScope, doc_id: str) -> M | None:
        """Read a visible document by ID, or return None when it is absent."""

    @abstractmethod
    async def list(self, scope: ProjectScope, *, newest_first: bool = False) -> list[M]:
        """Read visible documents in creation order or its reverse."""

    @abstractmethod
    async def insert(self, scope: ProjectScope, doc: M) -> M:
        """Insert a new document belonging to the caller's scope."""
