# pyright: strict
"""Projects: the `Project` model and its repository, `store.projects`, for the `projects` collection.

A project is one product being studied: its description, and later its personas, sites and scores. It belongs to one
workspace, and every read here is limited to a workspace's scope except `locate`, which exists so the
tenancy layer can find out which workspace to check the caller against.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from pymongo import ASCENDING, DESCENDING

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.scoped import read_page
from personascore.general.backend.store.sids import SidRepository, register
from personascore.ontology.backend.ids import WorkspaceId, id_pattern
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import StoredId, StoredModel

COLLECTION = "projects"


class Product(BaseModel):
    """What the project's product is, as the user described it."""

    model_config = ConfigDict(extra="ignore")

    url: str | None = Field(default=None, description="The product's website, if the user gave one.")
    description: str = Field(default="", description="A short description of the product in the user's words.")
    category: str = Field(default="", description='The kind of product in a few words: "product analytics".')
    alternatives: list[str] = Field(
        default_factory=list[str], description="The named products a buyer would compare it with."
    )


class Project(StoredModel):
    """One project of one workspace. `created_at` is when it was made."""

    # StoredId, narrowed: retyping the field as ProjectId would drop the `_id` alias and store the id under `id`.
    id: Annotated[StoredId, id_pattern("proj")] = Field(description="The project's id, stored as MongoDB's `_id`.")
    workspace_id: WorkspaceId = Field(description="The workspace the project belongs to.")
    name: str = Field(min_length=1, description="The project's name.")
    product: Product = Field(default_factory=Product, description="The product the project studies.")
    created_by: str = Field(description="The ID of the user who made it.")

    @property
    def scope(self) -> ProjectScope:
        """The scope of everything this project holds."""
        return ProjectScope(workspace_id=self.workspace_id, project_id=self.id)


class ProjectRepository:
    """Reads and writes projects, always within a workspace's scope."""

    def __init__(self, db: Db) -> None:
        self._coll = db[COLLECTION]
        self._sids = SidRepository(db)

    async def ensure_indexes(self) -> None:
        """`list` reads a workspace's projects newest first."""
        await self._coll.create_index([("workspace_id", ASCENDING), ("created_at", DESCENDING)])

        await self._coll.create_index([("workspace_id", ASCENDING), ("_id", ASCENDING)])

    async def page(self, scope: WorkspaceScope, cursor: str | None, limit: int) -> tuple[list[Project], str | None]:
        """The public project inventory in stable ID order."""
        return await read_page(scope, self._coll, Project, cursor, limit)

    async def insert(self, scope: WorkspaceScope, project: Project) -> Project:
        """Store a new project in the scope's workspace.

        Raises ValueError if the project names another workspace, so a caller cannot write outside the scope
        it was given.
        """
        if project.workspace_id != scope.workspace_id:
            raise ValueError(f"project {project.id} belongs to {project.workspace_id}, not the scope's {scope.workspace_id}")
        row = project.to_record()
        await self._coll.insert_one(row)
        await register(self._sids, COLLECTION, row)
        return project

    async def list(self, scope: WorkspaceScope) -> list[Project]:
        """The workspace's projects, newest first."""
        docs = await self._coll.find(scope.filter()).sort("created_at", DESCENDING).to_list()
        return [Project.model_validate(d) for d in docs]

    async def count(self, scope: WorkspaceScope) -> int:
        """How many projects the workspace holds."""
        return await self._coll.count_documents(scope.filter())

    async def get(self, scope: WorkspaceScope, project_id: str) -> Project | None:
        """The project with this id if it belongs to the scope's workspace, else None."""
        doc = await self._coll.find_one({"_id": project_id, **scope.filter()})
        return Project.model_validate(doc) if doc else None

    async def set_product(self, scope: WorkspaceScope, project_id: str, product: Product) -> Project | None:
        """Replace the project's product description. Returns the project as it now is, or None if it is not there."""
        await self._coll.update_one({"_id": project_id, **scope.filter()}, {"$set": {"product": product.model_dump()}})
        return await self.get(scope, project_id)

    async def locate(self, project_id: str) -> Project | None:
        """The project with this id in any workspace, or None.

        For the tenancy layer only (tenancy/scope.py), which must learn a project's workspace before it can
        check the caller's membership. Nothing else may use it: every other read takes a scope.
        """
        doc = await self._coll.find_one({"_id": project_id})
        return Project.model_validate(doc) if doc else None
