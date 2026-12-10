# pyright: strict
"""The base of everything a project holds: a document that names its tenant, and a repository that never leaves it.

Personas, captures, scorecards, evaluations, scoring runs and jobs all live inside one project of one workspace.
`ProjectDocument` gives each of them the two ids; `ScopedRepository` is the only way they are read and written,
and every one of its methods takes a `ProjectScope` first and filters by it. A repository for one collection
subclasses it to add that collection's indexes and its own queries, built on `_find` and `_count` so they stay
scoped too.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, ReturnDocument

from personascore.general.backend.store.contracts import ProjectRecords
from personascore.general.backend.store.database_types import Coll, Db
from personascore.general.backend.store.sids import COLLECTION_KINDS, SidRepository, register
from personascore.ontology.backend.ids import ProjectId, WorkspaceId
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import StoredModel, validated_fields


async def read_page[M: StoredModel](
    scope: WorkspaceScope | ProjectScope,
    collection: Coll,
    model: type[M],
    cursor: str | None,
    limit: int,
    *,
    where: Mapping[str, object] | None = None,
) -> tuple[list[M], str | None]:
    """Read at most one page and its lookahead by tenant and ID, without fetching the preceding records."""
    if limit < 1:
        raise ValueError("A page must contain at least one item.")
    query = {**(where or {}), **scope.filter(), "_id": {"$gt": cursor or ""}}
    rows = await collection.find(query).sort("_id", ASCENDING).limit(limit + 1).to_list()
    items = [model.model_validate(row) for row in rows[:limit]]
    return items, items[-1].id if len(rows) > limit else None


class ProjectDocument(StoredModel):
    """A stored document that belongs to one project of one workspace."""

    workspace_id: WorkspaceId = Field(description="The workspace the document belongs to.")
    project_id: ProjectId = Field(description="The project the document belongs to.")

    @property
    def scope(self) -> ProjectScope:
        """The scope the document was written under."""
        return ProjectScope(workspace_id=self.workspace_id, project_id=self.project_id)


class ScopedRepository[M: ProjectDocument](ProjectRecords[M]):
    """Reads and writes one collection of project documents, always within a project's scope.

    A document under another project, or another workspace, is invisible to every method: it reads as missing,
    and an update or delete aimed at it changes nothing.
    """

    def __init__(self, db: Db, collection: str, model: type[M]) -> None:
        self._coll = db[collection]
        self._model = model
        self._collection = collection
        self._sids = SidRepository(db)

    async def ensure_indexes(self) -> None:
        """The index every scoped read uses: a project's documents in the order they were made."""
        await self._coll.create_index([("workspace_id", ASCENDING), ("project_id", ASCENDING), ("created_at", ASCENDING)])

    async def insert(self, scope: ProjectScope, doc: M) -> M:
        """Store a new document in the scope's project.

        Raises ValueError if the document names another project or workspace, so a caller cannot write outside
        the scope it was given.
        """
        if doc.scope != scope:
            raise ValueError(
                f"{doc.id} belongs to {doc.project_id} of {doc.workspace_id}, not to the scope's {scope.project_id}"
            )
        doc = self._model.model_validate(doc.model_dump())
        row = doc.to_record()
        await self._coll.insert_one(row)
        await self._register(row)
        return doc

    async def insert_once(self, scope: ProjectScope, doc: M) -> M:
        """Materialize a deterministic import id once, returning the winner on a retry."""
        if doc.scope != scope:
            raise ValueError("document outside import scope")
        doc = self._model.model_validate(doc.model_dump())
        found = await self._coll.find_one_and_update(
            {"_id": doc.id, **scope.filter()},
            {"$setOnInsert": doc.to_record()},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        if found is None:
            raise RuntimeError("Upsert did not return the persisted document.")
        await self._register(found)
        return self._model.model_validate(found)

    async def _register(self, row: dict[str, Any]) -> None:
        """Assign an identity to a record persisted by this repository."""
        if self._collection in COLLECTION_KINDS:
            await register(self._sids, self._collection, row)

    async def get(self, scope: ProjectScope, doc_id: str) -> M | None:
        """The document with this id if it is in the scope's project, else None."""
        found = await self._coll.find_one({"_id": doc_id, **scope.filter()})
        return self._model.model_validate(found) if found else None

    async def list(self, scope: ProjectScope, *, newest_first: bool = False) -> list[M]:
        """Every document in the project, oldest first unless asked otherwise."""
        return await self._find(scope, {}, newest_first=newest_first)

    async def page(self, scope: ProjectScope, cursor: str | None, limit: int) -> tuple[list[M], str | None]:
        """A bounded slice in ID order for an external client walking this collection."""
        return await read_page(scope, self._coll, self._model, cursor, limit)

    async def _latest_by(
        self, scope: ProjectScope, field: str, values: list[str], where: Mapping[str, object]
    ) -> dict[str, M]:
        """Fetch only the newest row per visible subject, even when that subject has a long history."""
        rows = await self._coll.aggregate(
            [
                {"$match": {**where, field: {"$in": values}, **scope.filter()}},
                {"$sort": {"created_at": -1, "_id": -1}},
                {"$group": {"_id": "$" + field, "record": {"$first": "$$ROOT"}}},
            ]
        )
        return {row["_id"]: self._model.model_validate(row["record"]) async for row in rows}

    async def count(self, scope: ProjectScope) -> int:
        """How many documents the project holds in this collection."""
        return await self._count(scope, {})

    async def update(self, scope: ProjectScope, doc_id: str, patch: BaseModel) -> M | None:
        """Apply a typed change only when the resulting document validates and the stored version still matches."""
        fields = patch.model_dump(exclude_unset=True)
        if {"workspace_id", "project_id"} & set(fields):
            raise ValueError("a document never moves to another workspace or project")
        changes = validated_fields(self._model, fields)
        where = {"_id": doc_id, **scope.filter()}
        for _ in range(8):
            row = await self._coll.find_one(where)
            if row is None:
                return None
            # Validate the merged document before publishing any changes, including model-level invariants.
            revised = self._model.model_validate(row | changes)
            if not changes:
                return revised
            typed = revised.to_record()
            match = {**where, "$expr": {"$eq": ["$$ROOT", {"$literal": row}]}}
            found = await self._coll.find_one_and_update(
                match, {"$set": {name: typed[name] for name in changes}}, return_document=ReturnDocument.AFTER
            )
            if found is not None:
                return self._model.model_validate(found)
        raise ValueError(f"Record {doc_id} changed repeatedly during this update.")

    async def delete(self, scope: ProjectScope, doc_id: str) -> bool:
        """Delete the document if it is in the scope's project. Returns whether there was one."""
        result = await self._coll.delete_one({"_id": doc_id, **scope.filter()})
        return result.deleted_count == 1

    async def _find(self, scope: ProjectScope, where: Mapping[str, Any], *, newest_first: bool = False) -> list[M]:
        """The project's documents matching `where`, for a subclass's own queries. The scope always applies."""
        order = DESCENDING if newest_first else ASCENDING
        # The scope's filter last, so a `where` that named a tenant id could never widen the query.
        docs = await self._coll.find({**where, **scope.filter()}).sort("created_at", order).to_list()
        return [self._model.model_validate(d) for d in docs]

    async def _count(self, scope: ProjectScope, where: Mapping[str, Any]) -> int:
        """How many of the project's documents match `where`."""
        return await self._coll.count_documents({**where, **scope.filter()})
