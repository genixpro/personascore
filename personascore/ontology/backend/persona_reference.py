# pyright: strict
"""References used wherever a project selects a persona as an input."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from personascore.ontology.backend.ids import PersonaId, id_pattern

ListingId = Annotated[str, id_pattern("listing")]


class ProjectPersonaRef(BaseModel):
    """A persona that must belong to the consuming project."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["project"] = Field(description="A project-owned persona reference.")
    persona_id: PersonaId = Field(description="The project's persona id.")


class SharedPersonaRef(BaseModel):
    """A stable approved directory listing, independent of the consuming project."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["shared"] = Field(description="An approved shared persona reference.")
    listing_id: ListingId = Field(description="The public listing id, never a private share token.")


type PersonaReference = Annotated[ProjectPersonaRef | SharedPersonaRef, Field(discriminator="kind")]
