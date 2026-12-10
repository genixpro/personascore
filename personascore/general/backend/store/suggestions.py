# pyright: strict
"""What the model proposed for a project to confirm: a product description, personas, and a scorecard's questions.

Three collections, `product_analyses`, `persona_suggestion_sets` and `scorecard_drafts`, on `store.product_analyses`,
`store.persona_suggestion_sets` and `store.scorecard_drafts`. A document is one run's proposal and is never changed:
nothing in it is the project's own data until the user accepts it, which writes the project's product, adds
personas or creates a scorecard through the ordinary routes. Running again writes a new document; the newest
analysis and suggestions are the ones shown, and a scorecard's proposal is read by the job that made it.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.general.backend.store.scorecards import (
    CalibrationRecord,
    Criterion,
    ScorecardAuthoringSource,
    SharedPersonaVersion,
)
from personascore.ontology.backend.enums import BuyingRole
from personascore.ontology.backend.ids import JobId, ScorecardRevisionId, id_pattern
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import StoredId

ANALYSES = "product_analyses"
SUGGESTIONS = "persona_suggestion_sets"
DRAFTS = "scorecard_drafts"


class ProductAnalysis(ProjectDocument):
    """How one reading of the product's website proposed to describe the product. `created_at` is when it finished."""

    id: Annotated[StoredId, id_pattern("pan")] = Field(description="The reading's id, stored as MongoDB's `_id`.")
    job_id: JobId = Field(description="The job that produced it, which carries its cost.")
    model: str = Field(description="The model that read the site.")
    url: str = Field(description="The website that was read.")
    description: str = Field(description="What the product is, who it is for and what it does for them.")
    category: str = Field(default="", description="The kind of product in a few words.")
    alternatives: list[str] = Field(
        default_factory=list[str], description="The named products a buyer would compare it with."
    )
    created_by: str = Field(description="The ID of the user who asked for it.")


class PersonaSuggestion(BaseModel):
    """One persona the model proposed. It becomes a persona only when the user adds it."""

    id: str = Field(description="Its place in the suggestions, `suggestion_1` on, for the screen to tell them apart.")
    name: str = Field(min_length=1, description='A role: "Head of Product".')
    segment: str = Field(default="", description="Where they work.")
    description: str = Field(default="", description="What they are responsible for, want and worry about.")
    buying_role: BuyingRole = Field(description="The part they play when the product is bought.")
    weight: int = Field(ge=0, le=4, description="How much their opinion decides a purchase, 0 to 4.")
    reason: str = Field(default="", description="Why this person matters for this product, in a sentence.")


class PersonaSuggestionSet(ProjectDocument):
    """The personas one run proposed for a project. `created_at` is when it finished."""

    id: Annotated[StoredId, id_pattern("sug")] = Field(description="The set's id, stored as MongoDB's `_id`.")
    job_id: JobId = Field(description="The job that produced it, which carries its cost.")
    model: str = Field(description="The model that proposed them.")
    suggestions: list[PersonaSuggestion] = Field(description="The personas proposed, the most important first.")
    created_by: str = Field(description="The ID of the user who asked for them.")


class _Latest[M: ProjectDocument](ScopedRepository[M]):
    """A project's proposals of one kind, of which only the newest is read."""

    async def latest(self, scope: ProjectScope) -> M | None:
        """The project's newest proposal, or None if none has been made."""
        found = await self.list(scope, newest_first=True)
        return found[0] if found else None


class ProductAnalysisRepository(_Latest[ProductAnalysis]):
    """Reads and writes a project's website readings."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, ANALYSES, ProductAnalysis)


class PersonaSuggestionSetRepository(_Latest[PersonaSuggestionSet]):
    """Reads and writes a project's persona suggestions."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, SUGGESTIONS, PersonaSuggestionSet)


class ScorecardDraft(ProjectDocument):
    """The questions the model proposed for a scorecard a founder described. `created_at` is when it finished.

    Normal drafts stay private until the wizard publishes the preview. A maintenance draft supplies a backfill revision.
    """

    id: Annotated[StoredId, id_pattern("scd")] = Field(description="The proposal's id, stored as MongoDB's `_id`.")
    job_id: JobId = Field(description="The job that produced it, which carries its cost.")
    request_id: str = Field(description="The wizard draft it was proposed for.")
    model: str = Field(description="The model that proposed the questions.")
    criteria: list[Criterion] = Field(description="The checked questions, empty if no round was usable.")
    name: str | None = Field(default=None, description="The name the author entered before generating.")
    description: str | None = Field(default=None, description="The purpose used when generating the rubric.")
    authoring_source: ScorecardAuthoringSource | None = Field(
        default=None, description="The authoring source used in the draft."
    )
    base_scorecard_revision_id: ScorecardRevisionId | None = Field(
        default=None, description="The exact revision this proposal will replace."
    )
    calibration: CalibrationRecord | None = Field(default=None, description="Private results of the quality checks.")
    shared_versions: list[SharedPersonaVersion] = Field(
        default_factory=list, description="Approved versions read by the job."
    )
    created_by: str = Field(description="The ID of the user who asked for them.")


class ScorecardDraftRepository(ScopedRepository[ScorecardDraft]):
    """Reads and writes the questions proposed for described scorecards."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, DRAFTS, ScorecardDraft)

    async def for_job(self, scope: ProjectScope, job_id: str) -> ScorecardDraft | None:
        """The proposal one job produced, or None while it is still working or if it failed."""
        found = await self._find(scope, {"job_id": job_id})
        return found[0] if found else None
