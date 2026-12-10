# pyright: strict
"""Projects: the `Project` model and its repository, `store.projects`, for the `projects` collection.

A project is one product being studied: its brief, and later its personas, sites and scores. It belongs to one
organization, and every read here is limited to an organization's scope except `locate`, which exists so the
tenancy layer can find out which organization to check the caller against.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from pymongo import ASCENDING, DESCENDING

from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.scoped import read_page
from personascore.general.backend.store.sids import SidRepository, register
from personascore.ontology.backend.ids import OrgId, id_pattern
from personascore.ontology.backend.scope import OrgScope, ProjectScope
from personascore.ontology.backend.stored import StoredId, StoredModel

COLLECTION = "projects"


class Product(BaseModel):
    """What the project's product is, as the user described it."""

    model_config = ConfigDict(extra="ignore")

    url: str | None = Field(default=None, description="The product's website, if the user gave one.")
    brief: str = Field(default="", description="A short description of the product in the user's words.")
    category: str = Field(default="", description='The kind of product in a few words: "product analytics".')
    alternatives: list[str] = Field(
        default_factory=list[str], description="The named products a buyer would compare it with."
    )


class Project(StoredModel):
    """One project of one organization. `created_at` is when it was made."""

    # StoredId, narrowed: retyping the field as ProjectId would drop the `_id` alias and store the id under `id`.
    id: Annotated[StoredId, id_pattern("proj")] = Field(description="The project's id, stored as MongoDB's `_id`.")
    org_id: OrgId = Field(description="The organization the project belongs to.")
    name: str = Field(min_length=1, description="The project's name.")
    product: Product = Field(default_factory=Product, description="The product the project studies.")
    created_by: str = Field(description="The uid of the user who made it.")

    @property
    def scope(self) -> ProjectScope:
        """The scope of everything this project holds."""
        return ProjectScope(org_id=self.org_id, project_id=self.id)


class ProjectRepository:
    """Reads and writes projects, always within an organization's scope."""

    def __init__(self, db: Db) -> None:
        self._coll = db[COLLECTION]
        self._sids = SidRepository(db)

    async def ensure_indexes(self) -> None:
        """`list` reads an organization's projects newest first."""
        await self._coll.create_index([("org_id", ASCENDING), ("created_at", DESCENDING)])

        await self._coll.create_index([("org_id", ASCENDING), ("_id", ASCENDING)])

    async def page(self, scope: OrgScope, cursor: str | None, limit: int) -> tuple[list[Project], str | None]:
        """The public project inventory in stable ID order."""
        return await read_page(scope, self._coll, Project, cursor, limit)

    async def insert(self, scope: OrgScope, project: Project) -> Project:
        """Store a new project in the scope's organization.

        Raises ValueError if the project names another organization, so a caller cannot write outside the scope
        it was given.
        """
        if project.org_id != scope.org_id:
            raise ValueError(f"project {project.id} belongs to {project.org_id}, not the scope's {scope.org_id}")
        row = project.to_mongo()
        await self._coll.insert_one(row)
        await register(self._sids, COLLECTION, row)
        return project

    async def list(self, scope: OrgScope) -> list[Project]:
        """The organization's projects, newest first."""
        docs = await self._coll.find(scope.filter()).sort("created_at", DESCENDING).to_list()
        return [Project.model_validate(d) for d in docs]

    async def count(self, scope: OrgScope) -> int:
        """How many projects the organization holds."""
        return await self._coll.count_documents(scope.filter())

    async def get(self, scope: OrgScope, project_id: str) -> Project | None:
        """The project with this id if it belongs to the scope's organization, else None."""
        doc = await self._coll.find_one({"_id": project_id, **scope.filter()})
        return Project.model_validate(doc) if doc else None

    async def set_product(self, scope: OrgScope, project_id: str, product: Product) -> Project | None:
        """Replace the project's product description. Returns the project as it now is, or None if it is not there."""
        await self._coll.update_one({"_id": project_id, **scope.filter()}, {"$set": {"product": product.model_dump()}})
        return await self.get(scope, project_id)

    async def locate(self, project_id: str) -> Project | None:
        """The project with this id in any organization, or None.

        For the tenancy layer only (tenancy/scope.py), which must learn a project's organization before it can
        check the caller's membership. Nothing else may use it: every other read takes a scope.
        """
        doc = await self._coll.find_one({"_id": project_id})
        return Project.model_validate(doc) if doc else None
