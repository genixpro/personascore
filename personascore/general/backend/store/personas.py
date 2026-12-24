# pyright: strict
"""Personas: the `Persona` model and its repository, `store.personas`, for the `personas` collection.

A persona is one kind of person the product is for, as the project's owner described them: who they are, what
part they play when the product is bought, and their default authoring weight on committees. Persona research
is stored separately and points back here.
"""

from __future__ import annotations

from hashlib import sha256
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.persona_colors import PersonaColors
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.character import PersonaCharacter
from personascore.ontology.backend.enums import BuyingRole, PersonaColor, PurchaseContext
from personascore.ontology.backend.ids import id_pattern
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sections import ResearchModuleSelection, default_sections
from personascore.ontology.backend.stored import StoredId

COLLECTION = "personas"

# Default and maximum committee authoring weights.
MAX_AUTHORING_WEIGHT = 4
DEFAULT_COMMITTEE_WEIGHT = 2


def draft_persona_id(scope: ProjectScope, request_id: UUID) -> str:
    """The id a persona the creation wizard is drafting will have, fixed by the wizard's request id.

    Known before the persona exists, so its research can be priced first, and the same on every retry, so a
    repeated submission finds the persona it already made instead of adding a second.
    """
    return "per_" + sha256(f"{scope.workspace_id}/{scope.project_id}/wizard/{request_id}".encode()).hexdigest()


class Persona(ProjectDocument):
    """One persona of one project. `created_at` is when it was added."""

    id: Annotated[StoredId, id_pattern("per")] = Field(description="The persona's id, stored as MongoDB's `_id`.")
    name: str = Field(min_length=1, description='What the persona is called, usually a role: "Head of Product".')
    segment: str = Field(default="", description='Where they work: "20 to 80 person B2B software companies".')
    description: str = Field(
        default="", description="Who they are and what they care about, in the user's words. Put in front of the grader."
    )
    purchase_context: PurchaseContext = Field(
        default=PurchaseContext.professional,
        description="Whether the buyer acts for an organization or for personal or household needs.",
    )
    buying_role: BuyingRole = Field(default=BuyingRole.user, description="The part they play when the product is bought.")
    default_committee_weight: int = Field(
        default=DEFAULT_COMMITTEE_WEIGHT,
        ge=0,
        le=MAX_AUTHORING_WEIGHT,
        description="Default authoring weight when added to a committee, from 0 to 4.",
    )
    character: PersonaCharacter | None = Field(default=None, description="Generated fictional identity, once ready.")
    persona_color: PersonaColor = Field(default=PersonaColor.coral, description="Permanent project color of this persona.")
    favorited: bool = Field(default=False, description="Whether the persona is a favorite in its project.")
    source_snapshot_version: str | None = Field(default=None, description="The directory snapshot this persona came from.")
    copied_from_listing_id: str | None = Field(
        default=None,
        description="The approved directory listing it was copied from. Never an unlisted link's key, which is a "
        "capability; null for a persona made in the project or copied from a link.",
    )
    research_modules: ResearchModuleSelection = Field(
        default_factory=default_sections,
        description="The parts of the persona its research covers: the role and at least one more.",
    )
    created_by: str = Field(description="The ID of the user who added it.")


class PersonaPatch(BaseModel):
    """Fields that a validated persona edit may change."""

    name: str = Field(default="", description="Updated display name.")
    default_committee_weight: int = Field(
        default=DEFAULT_COMMITTEE_WEIGHT, ge=0, le=MAX_AUTHORING_WEIGHT, description="Updated default committee weight."
    )
    character: PersonaCharacter | None = Field(default=None, description="Updated fictional identity.")
    research_modules: ResearchModuleSelection = Field(
        default_factory=default_sections, description="Updated research module selection."
    )
    favorited: bool = Field(default=False, description="Updated project favorite status.")


class PersonaRepository(ScopedRepository[Persona]):
    """Reads and writes a project's personas."""

    def __init__(self, db: Db, colors: PersonaColors) -> None:
        super().__init__(db, COLLECTION, Persona)
        self._colors = colors

    async def ensure_indexes(self) -> None:
        """Index keyset reads beside the existing roster-order index."""
        await super().ensure_indexes()
        await self._coll.create_index([("workspace_id", 1), ("project_id", 1), ("_id", 1)])

    async def page(self, scope: ProjectScope, cursor: str | None, limit: int) -> tuple[list[Persona], str | None]:
        """Legacy colors must match the web roster on the first public page as well."""
        members, next_cursor = await super().page(scope, cursor, limit)
        if any("persona_color" not in p.model_fields_set for p in members):
            await self._colors.backfill(scope)
            return await super().page(scope, cursor, limit)
        return members, next_cursor

    async def _assign(self, scope: ProjectScope, doc: Persona) -> Persona:
        """Check scope before reserving a slot, including for directory imports."""
        if doc.scope != scope:
            raise ValueError(f"{doc.id} belongs to {doc.project_id}, not to the scope's {scope.project_id}")
        await self._colors.backfill(scope)
        color = await self._colors.reserve(scope, doc.id)
        return doc.model_copy(update={"persona_color": color})

    async def insert(self, scope: ProjectScope, doc: Persona) -> Persona:
        """A newly added persona takes the next permanent color."""
        return await super().insert(scope, await self._assign(scope, doc))

    async def insert_once(self, scope: ProjectScope, doc: Persona) -> Persona:
        """An import retry returns the original project's assignment."""
        return await super().insert_once(scope, await self._assign(scope, doc))

    async def get(self, scope: ProjectScope, doc_id: str) -> Persona | None:
        """Existing projects acquire their historic assignments before a persona is returned."""
        persona = await super().get(scope, doc_id)
        if persona and "persona_color" not in persona.model_fields_set:
            await self._colors.backfill(scope)
            return await super().get(scope, doc_id)
        return persona

    async def list(self, scope: ProjectScope, *, newest_first: bool = False) -> list[Persona]:
        """Return real assignments even on the first read of a older project roster."""
        members = await super().list(scope, newest_first=newest_first)
        if any("persona_color" not in p.model_fields_set for p in members):
            await self._colors.backfill(scope)
            return await super().list(scope, newest_first=newest_first)
        return members

    async def delete(self, scope: ProjectScope, doc_id: str) -> bool:
        """Keep a historical reservation even when deletion is the first operation after upgrade."""
        await self._colors.backfill(scope)
        return await super().delete(scope, doc_id)
