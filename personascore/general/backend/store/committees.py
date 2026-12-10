# pyright: strict
"""Saved groups of personas whose research can inform a drafted scorecard.

Member weights express their relative influence during authoring. Removing a persona unseats it from all of its
committees, and a committee can only inform a new draft while it has members.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Self, cast

from pydantic import BaseModel, Field, StringConstraints, model_validator

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.personas import MAX_AUTHORING_WEIGHT
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.ids import PersonaId, id_pattern
from personascore.ontology.backend.persona_reference import PersonaReference, ProjectPersonaRef
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import StoredId

COLLECTION = "committees"
NAME_MAX = 80
DESCRIPTION_MAX = 500


class CommitteeMember(BaseModel):
    """One persona on a committee and how much influence it has when drafting a scorecard."""

    persona_ref: PersonaReference | None = Field(default=None, description="The project persona or approved listing.")
    persona_id: PersonaId | None = Field(default=None, exclude=True, description="Legacy project persona input.")
    authoring_weight: int = Field(
        ge=0,
        le=MAX_AUTHORING_WEIGHT,
        description="Relative priority of this persona's needs when drafting a scorecard, from 0 to 4.",
    )

    @model_validator(mode="before")
    @classmethod
    def _legacy(cls, data: object) -> object:
        """Normalize old seats and old API requests into the same tagged reference."""
        if not isinstance(data, Mapping):
            return data
        fields = cast("Mapping[str, object]", data)
        if fields.get("persona_id") is not None and fields.get("persona_ref") is None:
            return {**fields, "persona_ref": {"kind": "project", "persona_id": fields["persona_id"]}}
        return fields

    @model_validator(mode="after")
    def _reference(self) -> Self:
        """Keep the legacy id readable for old callers and reject contradictory forms."""
        if self.persona_ref is None:
            raise ValueError("choose a persona for the committee")
        local = self.persona_ref.persona_id if isinstance(self.persona_ref, ProjectPersonaRef) else None
        if self.persona_id is not None and self.persona_id != local:
            raise ValueError("persona id and reference disagree")
        self.persona_id = local
        return self

    @property
    def ref(self) -> PersonaReference:
        """The normalized reference on a validated member."""
        return cast("PersonaReference", self.persona_ref)


class Committee(ProjectDocument):
    """A named group of a project's personas grouped for scorecard authoring. `created_at` is when it was made."""

    id: Annotated[StoredId, id_pattern("com")] = Field(description="The committee's id, stored as MongoDB's `_id`.")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX)] = Field(
        description='What the team calls the group: "Procurement buying committee".'
    )
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=DESCRIPTION_MAX)] = Field(
        default="", description="Whose judgment this group stands for, in the founder's words."
    )
    members: list[CommitteeMember] = Field(
        description="The personas on the committee, in the order shown. Empty only after its last persona was removed."
    )
    created_by: str = Field(description="The ID of the user who made it.")

    @model_validator(mode="after")
    def _each_persona_once(self) -> Self:
        """A persona sits on a committee once: a second seat would silently double its authoring weight."""
        ids = [m.ref for m in self.members]
        if len(set(ids)) != len(ids):
            raise ValueError("a persona is on the committee more than once")
        return self


class CommitteePatch(BaseModel):
    """Changes to a saved committee, with omitted fields left as they were."""

    name: str = Field(default="", description="Updated committee name.")
    description: str = Field(default="", description="Updated committee description.")
    members: list[CommitteeMember] = Field(default_factory=list, description="Updated committee seats.")


class CommitteeRepository(ScopedRepository[Committee]):
    """Reads and writes a project's committees."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, Committee)

    async def remove_member(self, scope: ProjectScope, persona_id: str) -> None:
        """Take a removed persona off every committee of the project, so no committee names someone who is gone."""
        seat = {"$or": [{"persona_id": persona_id}, {"persona_ref.kind": "project", "persona_ref.persona_id": persona_id}]}
        await self._coll.update_many({**scope.filter(), "members": {"$elemMatch": seat}}, {"$pull": {"members": seat}})
