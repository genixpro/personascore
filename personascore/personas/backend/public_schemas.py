# pyright: strict
"""Public persona and research report projections with the same research vocabulary as the application.

The public contract gate (`pscore lint`) holds v1 still: no new value in an enum a client may switch on. So v1 keeps
its own copies of the module and claim-kind enums, as published, and leaves out research of modules added after
them (psychographics) rather than send a value a v1 client cannot know. A later contract can offer it.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from personascore.general.backend.api.schemas import JobOut, Out
from personascore.ontology.backend import enums
from personascore.ontology.backend.character import PersonaCharacter
from personascore.ontology.backend.demographics import DemographicObservation
from personascore.ontology.backend.enums import Backing, BuyingRole, EvidenceKind, PersonaColor, PurchaseContext
from personascore.ontology.backend.ids import ClaimId, PersonaId, ProjectId, ResearchId, SourceId
from personascore.ontology.backend.measures import ResearchConfidence
from personascore.personas.backend import schemas


class ResearchModule(StrEnum):
    """A part of a persona its research covers. The user chooses them; the role is always one (sections.py)."""

    role = "role"
    pains = "pains"
    triggers = "triggers"
    objections = "objections"
    demographics = "demographics"
    tools = "tools"
    buying = "buying"


class ClaimKind(StrEnum):
    """What a researched claim about a persona says."""

    pain = "pain"
    trigger = "trigger"
    objection = "objection"
    demographic = "demographic"
    tool = "tool"
    buying_step = "buying_step"


_V1_MODULES = {str(m) for m in ResearchModule}
_V1_KINDS = {str(k) for k in ClaimKind}


class PersonaOut(Out):
    """One persona."""

    id: PersonaId = Field(description="The persona's id.")
    project_id: ProjectId = Field(description="The project it belongs to.")
    name: str = Field(description='What the persona is called, usually a role: "Head of Product".')
    segment: str = Field(description="Where they work. Empty when not given.")
    description: str = Field(description="Who they are and what they care about. Empty when not given.")
    character: PersonaCharacter | None = Field(default=None, description="Generated fictional identity, once ready.")
    persona_color: PersonaColor = Field(default=PersonaColor.coral, description="Permanent project color of this persona.")
    purchase_context: PurchaseContext = Field(
        default=PurchaseContext.professional,
        description="Whether the buyer acts for an organization or for personal or household needs.",
        exclude_if=lambda value: value == PurchaseContext.professional,
        json_schema_extra={"x-response-optional": True},
    )
    buying_role: BuyingRole = Field(description="The part they play when the product is bought.")
    default_committee_weight: int = Field(description="Default authoring weight when added to a committee, from 0 to 4.")
    research_modules: list[ResearchModule] = Field(description="Research modules selected for this persona.")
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
    kind: ClaimKind = Field(description="What kind of finding or hypothesis this is.")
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
    researched_modules: list[ResearchModule] = Field(description="Research modules covered by this report.")
    claims: list[ClaimOut] = Field(description="Findings and hypotheses from the modules covered by this report.")
    demographics: list[DemographicObservation] | None = Field(default=None, description="Structured observations, if found.")
    sources: list[SourceOut] = Field(description="Every page cited, each once.")
    searches: list[str] = Field(description="The web searches the provider ran.")


class PersonaDetailOut(PersonaOut):
    """One persona with its current research."""

    research: ResearchReportOut | None = Field(default=None, description="Its current research; null if it has none yet.")


def _v1_modules(modules: list[enums.ResearchModule]) -> list[str]:
    """The modules v1 knows, in order."""
    return [str(m) for m in modules if str(m) in _V1_MODULES]


def v1_persona(persona: schemas.PersonaOut) -> PersonaOut:
    """Use the v1 persona fields, independently of the web client's fields."""
    body = persona.model_dump(exclude={"favorited"})
    body["research_modules"] = _v1_modules(persona.research_modules)
    return PersonaOut.model_validate(body)


def v1_detail(detail: schemas.PersonaDetailOut) -> PersonaDetailOut:
    """A persona and its research report as v1 publishes them, with sources projected to their public fields."""
    body = detail.model_dump(exclude={"favorited", "research"})
    body["research_modules"] = _v1_modules(detail.research_modules)
    if detail.research is not None:
        research = detail.research.model_dump(exclude={"psychographics"})
        research["researched_modules"] = _v1_modules(detail.research.researched_modules)
        research["claims"] = [c for c in research["claims"] if str(c["kind"]) in _V1_KINDS]
        body["research"] = research
    return PersonaDetailOut.model_validate(body)
