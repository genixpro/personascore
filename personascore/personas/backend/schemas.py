# pyright: strict
"""The personas module's request and response shapes: personas, what research found about them, and committees."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from personascore.general.backend.api.schemas import AddressedOut, JobOut, Out, optional_response_fields
from personascore.general.backend.store.committees import DESCRIPTION_MAX as COMMITTEE_DESCRIPTION_MAX
from personascore.general.backend.store.committees import NAME_MAX as COMMITTEE_NAME_MAX
from personascore.general.backend.store.committees import CommitteeMember
from personascore.general.backend.store.personas import DEFAULT_COMMITTEE_WEIGHT, MAX_AUTHORING_WEIGHT
from personascore.ontology.backend.character import PersonaCharacter
from personascore.ontology.backend.demographics import DemographicObservation
from personascore.ontology.backend.enums import (
    Backing,
    BuyingRole,
    ClaimKind,
    EvidenceKind,
    PersonaColor,
    PurchaseContext,
    ResearchModule,
)
from personascore.ontology.backend.ids import ClaimId, CommitteeId, PersonaId, ProjectId, ResearchId, SourceId, SuggestionsId
from personascore.ontology.backend.measures import ResearchConfidence
from personascore.ontology.backend.persona_reference import PersonaReference
from personascore.ontology.backend.psychographics import PsychographicObservation
from personascore.ontology.backend.sections import ResearchModuleSelection

# Limits on what the add-persona form accepts: generous for real input, small enough that a persona always fits in
# a grading prompt whole.
NAME_MAX = 120
SEGMENT_MAX = 200
DESCRIPTION_MAX = 3000


class ResearchSettings(BaseModel):
    """A new selection of modules to save when starting persona research."""

    model_config = ConfigDict(extra="forbid")

    research_modules: ResearchModuleSelection = Field(description="The modules to research: the role and at least one more.")


class PersonaOut(AddressedOut):
    """One persona."""

    id: PersonaId = Field(description="The persona's id.")
    project_id: ProjectId = Field(description="The project it belongs to.")
    name: str = Field(description='What the persona is called, usually a role: "Head of Product".')
    segment: str = Field(description="Where they work. Empty when not given.")
    description: str = Field(description="Who they are and what they care about. Empty when not given.")
    character: PersonaCharacter | None = Field(default=None, description="Generated fictional identity, once ready.")
    persona_color: PersonaColor = Field(default=PersonaColor.coral, description="Permanent project color of this persona.")
    favorited: bool = Field(default=False, description="Whether the persona is a favorite in its project.")
    purchase_context: PurchaseContext = Field(
        default=PurchaseContext.professional,
        description="Whether the buyer acts for an organization or for personal or household needs.",
        exclude_if=lambda value: value == PurchaseContext.professional,
        json_schema_extra={"x-response-optional": True},
    )
    buying_role: BuyingRole = Field(description="The part they play when the product is bought.")
    default_committee_weight: int = Field(description="Default authoring weight when added to a committee, from 0 to 4.")
    research_modules: list[ResearchModule] = Field(
        description="The parts its research covers: the role and at least one more."
    )
    created_at: datetime = Field(description="When it was added (UTC).")
    copied_from_listing_id: str | None = Field(
        default=None, description="The directory listing it was copied from; null if it was not copied from one."
    )
    character_job: JobOut | None = Field(default=None, description="Latest character generation job.")
    researched_at: datetime | None = Field(
        default=None, description="When its current research was written (UTC); null if it has never been researched."
    )
    research_job: JobOut | None = Field(
        default=None,
        description="Its newest research run, whatever its state: how far it has got, or why it failed. Null if none.",
    )


class PersonaFavorite(BaseModel):
    """The desired favorite status for a project persona."""

    model_config = ConfigDict(extra="forbid")

    favorited: bool = Field(description="Whether to favorite this persona in its project.")


class SourceOut(Out):
    """One page research cites."""

    id: SourceId = Field(description="The source's id within its research.")
    url: str | None = Field(default=None, description="The page's address; null when only its site is known.")
    domain: str = Field(description='The site it is on, "reddit.com". Empty when not known.')
    title: str = Field(description="The page's title. Empty when the provider gave none.")
    kind: EvidenceKind = Field(description="What sort of source it is, by its site.")


class ClaimOut(Out):
    """One thing research says about a persona."""

    id: ClaimId = Field(description="The claim's id within its research.")
    kind: ClaimKind = Field(description="Which section it belongs to: a pain, a trigger, a tool and so on.")
    confidence: ResearchConfidence | None = Field(
        description="Model assessment of how strongly the evidence supports this statement or estimate.",
        exclude_if=lambda value: value is None,
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    statement: str = Field(description="The claim, in one sentence.")
    source_ids: list[SourceId] = Field(description="The sources the provider tied to it. Empty for a hypothesis.")
    backing: Backing = Field(description="How it is backed: first-hand sources, other sources, or none.")


class ResearchReportOut(Out):
    """What one research run found about a persona."""

    model_config = ConfigDict(json_schema_extra=optional_response_fields)

    id: ResearchId = Field(description="The research's id.")
    created_at: datetime = Field(description="When it was written (UTC).")
    model: str = Field(description="The model that searched, read and wrote it.")
    role_summary: str = Field(description="What this person is responsible for, in a few sentences.")
    role_confidence: ResearchConfidence | None = Field(
        description="Model assessment of the evidence supporting the role summary.",
        exclude_if=lambda value: value is None,
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    role_source_ids: list[SourceId] = Field(description="The sources the provider tied to the role summary.")
    researched_modules: list[ResearchModule] = Field(
        description="The research_modules the run was asked for. A section not listed was not researched, not found empty."
    )
    claims: list[ClaimOut] = Field(description="The claims of the research_modules asked for, hypotheses included.")
    demographics: list[DemographicObservation] | None = Field(
        default=None,
        description="Structured observations, null on legacy research.",
        json_schema_extra={"x-response-optional": True},
    )
    psychographics: list[PsychographicObservation] | None = Field(
        default=None,
        description="Published trait ratings and survey shares; null when the section was not researched.",
        json_schema_extra={"x-response-optional": True},
    )
    sources: list[SourceOut] = Field(description="Every page cited, each once.")
    searches: list[str] = Field(description="The web searches the provider ran.")


class PersonaDetailOut(PersonaOut):
    """One persona with its current research."""

    research: ResearchReportOut | None = Field(default=None, description="Its current research; null if it has none yet.")


class PersonaSuggestionOut(Out):
    """One persona the model proposed. It is not a persona until it is added."""

    id: str = Field(description="Its place in the suggestions, `suggestion_1` on.")
    name: str = Field(description="A role.")
    segment: str = Field(description="Where they work.")
    description: str = Field(description="What they are responsible for, want and worry about.")
    buying_role: BuyingRole = Field(description="The part they play when the product is bought.")
    weight: int = Field(description="How much their opinion decides a purchase, 0 to 4.")
    reason: str = Field(description="Why this person matters for this product.")


class PersonaSuggestionSetOut(Out):
    """The newest personas suggested for the project, and the newest suggestion run."""

    id: SuggestionsId | None = Field(default=None, description="Newest completed suggestion set ID.")
    job: JobOut | None = Field(default=None, description="The newest suggestion run; null if none was started.")
    created_at: datetime | None = Field(default=None, description="When the suggestions were written; null if none yet.")
    suggestions: list[PersonaSuggestionOut] = Field(
        default_factory=list[PersonaSuggestionOut],
        description="The newest finished run's suggestions, without any the project has since added.",
    )


# A request body, so a plain BaseModel: `Out`'s defaults-are-present rule only describes responses.
class PersonaCreate(BaseModel):
    """The body of POST /api/projects/{project_id}/personas: what the add-persona form collects."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX)] = Field(
        description='What the persona is called, usually a role: "Head of Product".'
    )
    segment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=SEGMENT_MAX)] = Field(
        default="", description='Where they work: "20 to 80 person B2B software companies". Optional.'
    )
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=DESCRIPTION_MAX)] = Field(
        default="", description="Who they are, what they are trying to do and what worries them. Optional."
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


class NewPersona(PersonaCreate):
    """The body of POST /api/projects/{project_id}/personas/wizard: what the creation wizard collects."""

    request_id: UUID = Field(
        description="Made by the wizard when it opens and kept across retries; fixes the new persona's id."
    )
    research_modules: ResearchModuleSelection = Field(
        description="The parts of the persona to research: the role and at least one more."
    )
    quote_id: str | None = Field(
        default=None,
        description="The research price the user accepted, priced with this request id. Without one the "
        "wizard is refused (409) and nothing is written.",
    )


class CommitteeCreate(BaseModel):
    """The body of POST /api/projects/{project_id}/committees: a new committee and who sits on it."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=COMMITTEE_NAME_MAX)] = Field(
        description='What the team calls the group: "Procurement buying committee".'
    )
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=COMMITTEE_DESCRIPTION_MAX)] = Field(
        default="", description="Whose judgment this group stands for. Optional."
    )
    members: list[CommitteeMember] = Field(
        min_length=1, description="The project's personas on the committee, each once, with their authoring weights."
    )


class CommitteeEdit(BaseModel):
    """The body of PATCH /api/projects/{project_id}/committees/{committee_id}. Left-out fields keep their value."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=COMMITTEE_NAME_MAX)] | None = (
        Field(default=None, description="A new name.")
    )
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=COMMITTEE_DESCRIPTION_MAX)] | None = (
        Field(default=None, description="A new description; empty clears it.")
    )
    members: list[CommitteeMember] | None = Field(
        default=None, min_length=1, description="Everyone on the committee from now on, replacing the current members."
    )


class CommitteeMemberOut(Out):
    """One persona on a committee, as a member list shows it."""

    persona_id: PersonaId | None = Field(default=None, description="Legacy id for a project persona.")
    persona_ref: PersonaReference | None = Field(default=None, description="The member's common reference.")
    available: bool = Field(default=True, description="Whether the member can inform a new scorecard.")
    buying_role: BuyingRole | None = Field(default=None, description="The member's current buying role.")
    name: str = Field(description="The persona's name.")
    persona_color: PersonaColor | None = Field(description="Permanent color for a project persona.")
    character: PersonaCharacter | None = Field(description="Generated fictional identity, once ready.")
    authoring_weight: int = Field(
        description="Relative priority of this persona's needs when drafting a scorecard, from 0 to 4."
    )


class CommitteeOut(AddressedOut):
    """A saved committee of the project's personas."""

    id: CommitteeId = Field(description="The committee's id.")
    project_id: ProjectId = Field(description="The project it belongs to.")
    name: str = Field(description="What the team calls the group.")
    description: str = Field(description="Whose judgment it stands for. Empty when not given.")
    members: list[CommitteeMemberOut] = Field(
        description="Its personas still in the project, in order. Empty after its last persona was removed."
    )
    created_at: datetime = Field(description="When it was made (UTC).")
