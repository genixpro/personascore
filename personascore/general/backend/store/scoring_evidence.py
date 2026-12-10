# pyright: strict
"""Persist the PDF and metadata used to score a web page or native document."""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import Field, model_validator

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.ontology.backend.ids import id_pattern
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import StoredId

COLLECTION = "scoring_evidence"


class ScoringEvidence(ProjectDocument):
    """Evidence for one scoring input and its preparation outcome."""

    id: Annotated[StoredId, id_pattern("evd")] = Field(description="The capture's id, stored as MongoDB's `_id`.")
    url: str | None = Field(default=None, description="Submitted address for a web capture.")
    final_url: str | None = Field(default=None, description="The address that answered, after redirects.")
    viewport: Viewport | None = Field(default=None, description="The screen size of a web capture.")
    outcome: CaptureOutcome = Field(description="How the attempt ended. Only `ok` can be graded.")
    detail: str | None = Field(default=None, description="For a capture that is not `ok`: what happened, for the user.")
    preparation_version: str | None = Field(default=None, description="Pinned normalization version for native evidence.")
    document_id: str | None = Field(default=None, description="Prepared document whose PDF supplies this evidence.")
    cover_path: str | None = Field(default=None, description="Private first-page thumbnail.")
    pdf_path: str | None = Field(default=None, description="Where the PDF of page_count is in the file store.")
    text_path: str | None = Field(default=None, description="Where the page's visible text is in the file store.")
    page_count: int = Field(default=0, ge=0, description="Number of pages in the evidence PDF.")
    frames_skipped: int = Field(
        default=0, ge=0, description="How many scroll positions were left out because the page is longer than the cap."
    )
    page_height: int | None = Field(default=None, ge=0, description="The page's full height in CSS pixels.")
    pdf_sha256: str | None = Field(default=None, description="SHA-256 of the PDF, so an unchanged page can be recognised.")

    @model_validator(mode="after")
    def _ok_has_its_files(self) -> Self:
        """A capture that succeeded has a PDF with at least one PDF page; one that did not has neither."""
        if self.document_id is None and (self.url is None or self.viewport is None):
            raise ValueError("web captures require a URL and viewport")
        if self.document_id is not None and (self.url is not None or self.viewport is not None):
            raise ValueError("document evidence has no web address or viewport")
        if self.outcome == CaptureOutcome.ok:
            if not self.pdf_path or self.page_count < 1:
                raise ValueError("a capture that succeeded needs its PDF and at least one PDF page")
        elif self.pdf_path or self.page_count:
            raise ValueError("a capture that did not succeed holds no pages")
        return self


class ScoringEvidenceRepository(ScopedRepository[ScoringEvidence]):
    """Reads and writes a project's captures."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, ScoringEvidence)

    async def missing_covers(self, limit: int = 12) -> list[ScoringEvidence]:
        """Select a bounded batch of legacy evidence across projects for background migration."""
        rows = self._coll.find({"outcome": "ok", "cover_path": None, "cover_unavailable": {"$ne": True}}).limit(limit)
        return [ScoringEvidence.model_validate(row) async for row in rows]

    async def finish_cover(self, scope: ProjectScope, evidence_id: str, path: str | None) -> None:
        """Record a completed migration or a permanently missing historical capture."""
        await self._coll.update_one(
            {**scope.filter(), "_id": evidence_id}, {"$set": {"cover_path": path, "cover_unavailable": path is None}}
        )
