# pyright: strict
"""The persona shapes of the public v1 contract, frozen as published, and the conversion from the app's own.

The app's shapes grow with the product. Customers' integrations were written against v1, which the public API
contract gate (`pscore lint`) holds still: no new required field, no new value in an enum a client may switch on.
So the public routes answer in these copies. Each class keeps the name of the app's shape it copies, because the
published contract names its schemas by class. Research of the sections added after v1 (demographics, tools,
buying) is left out of v1 answers rather than sent as kinds a v1 client cannot know; a later contract version can
offer it as an addition.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from personascore.general.backend.api.schemas import JobOut, Out
from personascore.ontology.backend.character import PersonaCharacter
from personascore.ontology.backend.enums import Backing, BuyingRole, EvidenceKind, PersonaColor
from personascore.ontology.backend.ids import ClaimId, PersonaId, ProjectId, ResearchId, SourceId
from personascore.ontology.backend.measures import ResearchConfidence
from personascore.personas.backend import schemas


class ClaimKind(StrEnum):
    """What a researched claim about a persona says, as v1 publishes it."""

    pain = "pain"
    trigger = "trigger"
    objection = "objection"


class PersonaOut(Out):
    """One persona."""

    id: PersonaId = Field(description="The persona's id.")
    project_id: ProjectId = Field(description="The project it belongs to.")
    name: str = Field(description='What the persona is called, usually a role: "Head of Product".')
    segment: str = Field(description="Where they work. Empty when not given.")
    description: str = Field(description="Who they are and what they care about. Empty when not given.")
    character: PersonaCharacter | None = Field(default=None, description="Generated fictional identity, once ready.")
    persona_color: PersonaColor = Field(default=PersonaColor.coral, description="Permanent project color of this persona.")
    buying_role: BuyingRole = Field(description="The part they play when the product is bought.")
    weight: int = Field(description="How much their score counts in a panel's average, 0 to 4.")
    created_at: datetime = Field(description="When it was added (UTC).")
    character_job: JobOut | None = Field(default=None, description="Latest character generation job.")
    researched_at: datetime | None = Field(
        default=None, description="When its current research was written (UTC); null if it has never been researched."
    )
    research_job: JobOut | None = Field(
        default=None,
        description="Its newest research run, whatever its state: how far it has got, or why it failed. Null if none.",
    )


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
    kind: ClaimKind = Field(description="A pain, a trigger or an objection.")
    confidence: ResearchConfidence | None = Field(
        description="Model assessment of how strongly the evidence supports this statement or estimate.",
        exclude_if=lambda value: value is None,
        default=None,
        json_schema_extra={"x-response-optional": True},
    )
    statement: str = Field(description="The claim, in one sentence.")
    source_ids: list[SourceId] = Field(description="The sources the provider tied to it. Empty for a hypothesis.")
    backing: Backing = Field(description="How it is backed: first-hand sources, other sources, or none.")


class ResearchOut(Out):
    """What one research run found about a persona."""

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
    claims: list[ClaimOut] = Field(description="The pains, triggers and objections, hypotheses included.")
    sources: list[SourceOut] = Field(description="Every page cited, each once.")
    searches: list[str] = Field(description="The web searches the provider ran.")


class PersonaDetailOut(PersonaOut):
    """One persona with its current research."""

    research: ResearchOut | None = Field(default=None, description="Its current research; null if it has none yet.")


_V1_KINDS = {str(kind) for kind in ClaimKind}


def v1_persona(persona: schemas.PersonaOut) -> PersonaOut:
    """Use the v1 persona fields, independently of the web client's fields."""
    return PersonaOut.model_validate(persona.model_dump(exclude={"sections", "favorited"}))


def v1_detail(detail: schemas.PersonaDetailOut) -> PersonaDetailOut:
    """A persona and its research as v1 sends them, keeping only the kinds of claim v1 publishes."""
    body = detail.model_dump(exclude={"sections", "favorited", "research"})
    if detail.research is not None:
        research = detail.research.model_dump(exclude={"sections", "demographics"})
        research["claims"] = [c for c in research["claims"] if str(c["kind"]) in _V1_KINDS]
        body["research"] = research
    return PersonaDetailOut.model_validate(body)
