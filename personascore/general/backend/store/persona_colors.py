# pyright: strict
"""Permanent color reservations, retained when a persona leaves its project."""

from pydantic import Field
from pymongo.errors import DuplicateKeyError

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.enums import PersonaColor
from personascore.ontology.backend.ids import PersonaId
from personascore.ontology.backend.scope import ProjectScope


class ColorSlot(ProjectDocument):
    """One ordinal stays reserved after the persona is deleted."""

    persona_id: PersonaId = Field(description="Permanent identity within this panel.")
    ordinal: int = Field(ge=0, description="Zero-based insertion order, cycling through the palette.")


class PersonaColors(ScopedRepository[ColorSlot]):
    """Two unique project-scoped indexes keep retries and concurrent assignments in order."""

    def __init__(self, db: Db) -> None:
        self._db = db
        super().__init__(db, "persona_colors", ColorSlot)

    async def ensure_indexes(self) -> None:
        """Reserve each ordinal and each persona at most once within a tenant."""
        for key in ("ordinal", "persona_id"):
            await self._coll.create_index([("workspace_id", 1), ("project_id", 1), (key, 1)], unique=True)

    async def reserve(self, scope: ProjectScope, persona_id: str) -> PersonaColor:
        """Competing inserts retry against the winning ordinal; retries of one ID recover its color."""
        where = {**scope.filter(), "persona_id": persona_id}
        while True:
            existing = await self._coll.find_one(where)
            if existing:
                ordinal = int(existing["ordinal"])
                break
            last = await self._coll.find_one(scope.filter(), sort=[("ordinal", -1)])
            ordinal = int(last["ordinal"]) + 1 if last else 0
            try:
                slot = ColorSlot(
                    id=f"{scope.workspace_id}/{scope.project_id}/{persona_id}",
                    workspace_id=scope.workspace_id,
                    project_id=scope.project_id,
                    persona_id=persona_id,
                    ordinal=ordinal,
                )
                await self.insert(scope, slot)
                break
            except DuplicateKeyError:
                continue
        palette = tuple(PersonaColor)
        return palette[ordinal % len(palette)]

    async def backfill(self, scope: ProjectScope) -> None:
        """Give older project personas stable colors before reserving new entries."""
        missing = {**scope.filter(), "persona_color": None}
        collection = self._db["personas"]
        cursor = collection.find(missing, {"_id": 1}).sort([("created_at", 1), ("_id", 1)])
        async for row in cursor:
            color = await self.reserve(scope, row["_id"])
            await collection.update_one({"_id": row["_id"], **missing}, {"$set": {"persona_color": color}})
