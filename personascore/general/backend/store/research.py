# pyright: strict
"""Persona research: the `PersonaResearchReport` model and its repository, `store.research`, for `persona_research`.

One document is what one research run found about one persona: a summary of the role, the claims of the researched_modules it
was asked for and the sources the model provider tied to them. A document is never changed. Researching a persona
again writes a new one, and the newest is the persona's current research, so anything graded with an older one
can still say which it used.
"""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import Field, model_validator
from pymongo import ASCENDING

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.demographics import DemographicObservation
from personascore.ontology.backend.enums import Backing, ClaimKind, ResearchModule
from personascore.ontology.backend.evidence import Claim, Source, backing_of
from personascore.ontology.backend.ids import JobId, PersonaId, SourceId, id_pattern
from personascore.ontology.backend.measures import ResearchConfidence
from personascore.ontology.backend.psychographics import PsychographicObservation
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sections import ResearchModuleSelection, default_sections, kinds_in
from personascore.ontology.backend.stored import StoredId

COLLECTION = "persona_research_reports"


class PersonaResearchReport(ProjectDocument):
    """What one research run found about one persona. `created_at` is when the run finished."""

    id: Annotated[StoredId, id_pattern("res")] = Field(description="The research's id, stored as MongoDB's `_id`.")
    persona_id: PersonaId = Field(description="The persona it is about.")
    source_snapshot_version: str | None = Field(default=None, description="Source snapshot version for imported research.")
    job_id: JobId | None = Field(default=None, description="The job that produced it, which carries its cost.")
    foreground: bool = Field(default=False, description="Whether this research ran directly in a local terminal.")
    model: str = Field(description="The model that searched, read and wrote it.")
    role_summary: str = Field(default="", description="What this person is responsible for, in a few sentences.")
    role_confidence: ResearchConfidence | None = Field(
        description="Model assessment of the evidence supporting the role summary.",
        default=None,
        exclude_if=lambda value: value is None,
    )
    role_source_ids: list[SourceId] = Field(
        default_factory=list[SourceId], description="The sources the provider tied to the role summary, set by code."
    )
    claims: list[Claim] = Field(description="The claims found for the researched_modules asked for, hypotheses included.")
    demographics: list[DemographicObservation] | None = Field(
        default=None, description="Structured demographic observations. Null on legacy research."
    )
    psychographics: list[PsychographicObservation] | None = Field(
        default=None,
        description="Structured psychographic figures. Null when the section was not researched.",
        exclude_if=lambda value: value is None,
    )
    sources: list[Source] = Field(default_factory=list[Source], description="Every page the provider cited, each once.")
    searches: list[str] = Field(
        default_factory=list[str], description="The web searches the provider ran, as it reported them."
    )
    researched_modules: ResearchModuleSelection = Field(
        default_factory=default_sections,
        description="The modules this run covered. An omitted module was outside the research scope.",
    )
    created_by: str = Field(description="The ID of the user who asked for it.")

    @model_validator(mode="after")
    def _citations_resolve(self) -> Self:
        """Ids are unique, and every source a claim or the summary cites is one of this research's sources."""
        if sum((self.job_id is not None, self.source_snapshot_version is not None, self.foreground)) != 1:
            raise ValueError("research needs exactly one origin: job, catalog version or foreground invocation")
        source_ids = [s.id for s in self.sources]
        claim_ids = [c.id for c in self.claims]
        if len(set(source_ids)) != len(source_ids) or len(set(claim_ids)) != len(claim_ids):
            raise ValueError("source ids and claim ids must each be unique within a research")
        cited = {sid for c in self.claims for sid in c.source_ids} | set(self.role_source_ids)
        # Structured observations must resolve evidence inside this same research run.
        if self.demographics is not None:
            if ResearchModule.demographics not in self.researched_modules:
                raise ValueError("demographic observations require the demographics section")
            if len({item.data.metric for item in self.demographics}) != len(self.demographics):
                raise ValueError("demographic metrics must be unique")
            cited.update({sid for item in self.demographics for sid in item.citations()})
        # A trait is kept once, however its publisher capitalised it, so the profile never shows two figures for it.
        if self.psychographics is not None:
            if ResearchModule.psychographics not in self.researched_modules:
                raise ValueError("psychographic figures require the psychographics section")
            traits = {(item.data.dimension, item.data.trait.casefold()) for item in self.psychographics}
            if len(traits) != len(self.psychographics):
                raise ValueError("research keeps one figure per trait")
            cited.update({sid for item in self.psychographics for sid in item.citations()})
        if unknown := cited - set(source_ids):
            raise ValueError(f"cites sources this research does not hold: {sorted(unknown)}")
        # A claim of a section the run was not asked for would be shown and graded as if the user wanted it.
        asked = kinds_in(self.researched_modules)
        if stray := sorted({c.kind for c in self.claims if ClaimKind(c.kind) not in asked}):
            raise ValueError(f"holds claims of researched_modules it was not asked for: {stray}")
        return self

    def sources_of(self, claim: Claim) -> list[Source]:
        """The sources tied to one of this research's claims, in the order the claim lists them."""
        by_id = {s.id: s for s in self.sources}
        return [by_id[sid] for sid in claim.source_ids]

    def backing(self, claim: Claim) -> Backing:
        """How one of this research's claims is backed, from the kinds of its sources."""
        return backing_of(self.sources_of(claim))

    @property
    def findings(self) -> list[Claim]:
        """The claims the provider tied to at least one source: what may be shown and used as found."""
        return [c for c in self.claims if c.source_ids]

    @property
    def hypotheses(self) -> list[Claim]:
        """The claims with no source: kept so the user can see what was guessed, never used as findings."""
        return [c for c in self.claims if not c.source_ids]


class ResearchRepository(ScopedRepository[PersonaResearchReport]):
    """Reads and writes a project's persona research."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, PersonaResearchReport)

    async def ensure_indexes(self) -> None:
        """The scoped index, and one for a persona's research in the order it was written."""
        await super().ensure_indexes()
        await self._coll.create_index(
            [("workspace_id", ASCENDING), ("project_id", ASCENDING), ("persona_id", ASCENDING), ("created_at", ASCENDING)]
        )

    async def produced_by(self, scope: ProjectScope, job_id: str) -> bool:
        """Whether this job durably delivered research."""
        return bool(await self._count(scope, {"job_id": job_id}))

    async def latest_for(self, scope: ProjectScope, persona_id: str) -> PersonaResearchReport | None:
        """The persona's current research: the newest written, or None if it has never been researched."""
        found = await self._find(scope, {"persona_id": persona_id}, newest_first=True)
        return found[0] if found else None

    async def latest_by_persona(
        self, scope: ProjectScope, personas: list[str] | None = None
    ) -> dict[str, PersonaResearchReport]:
        """Each researched persona's current research, by persona id."""
        if personas is not None:
            return await self._latest_by(scope, "persona_id", personas, {})
        latest: dict[str, PersonaResearchReport] = {}
        # Oldest first, so a later document for the same persona replaces the earlier one.
        for research in await self.list(scope):
            latest[research.persona_id] = research
        return latest
