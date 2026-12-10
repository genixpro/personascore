# pyright: strict
"""Captures: the `Capture` model and its repository, `store.captures`, for the `captures` collection.

A capture is one page as a visitor would scroll it at one screen size: a PDF of overlapping screenshots and the
page's visible text, both in the file store. A capture that could not be made is stored too, with why, so a run
can say "this site refuses automated capture" instead of failing without a reason.
"""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import Field, model_validator

from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.ontology.backend.ids import id_pattern
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import StoredId

COLLECTION = "captures"


class Capture(ProjectDocument):
    """One attempt to capture one page at one screen size. `created_at` is when it was taken."""

    id: Annotated[StoredId, id_pattern("cap")] = Field(description="The capture's id, stored as MongoDB's `_id`.")
    url: str = Field(description="The address that was asked for.")
    final_url: str | None = Field(default=None, description="The address that answered, after redirects.")
    viewport: Viewport = Field(description="The screen size it was taken at.")
    outcome: CaptureOutcome = Field(description="How the attempt ended. Only `ok` can be graded.")
    detail: str | None = Field(default=None, description="For a capture that is not `ok`: what happened, for the user.")
    preparation_version: str | None = Field(default=None, description="Pinned normalization version for native evidence.")
    original_digest: str | None = Field(default=None, description="SHA-256 of the native original.")
    original_path: str | None = Field(default=None, description="The validated native document.")
    cover_path: str | None = Field(default=None, description="Private first-page thumbnail.")
    pdf_path: str | None = Field(default=None, description="Where the PDF of frames is in the file store.")
    text_path: str | None = Field(default=None, description="Where the page's visible text is in the file store.")
    frames: int = Field(default=0, ge=0, description="How many screenshots the PDF holds, one per PDF page.")
    frames_skipped: int = Field(
        default=0, ge=0, description="How many scroll positions were left out because the page is longer than the cap."
    )
    page_height: int | None = Field(default=None, ge=0, description="The page's full height in CSS pixels.")
    digest: str | None = Field(default=None, description="SHA-256 of the PDF, so an unchanged page can be recognised.")

    @model_validator(mode="after")
    def _ok_has_its_files(self) -> Self:
        """A capture that succeeded has a PDF with at least one frame; one that did not has neither."""
        if self.outcome == CaptureOutcome.ok:
            if not self.pdf_path or self.frames < 1:
                raise ValueError("a capture that succeeded needs its PDF and at least one frame")
        elif self.pdf_path or self.frames:
            raise ValueError("a capture that did not succeed holds no frames")
        return self


class CaptureRepository(ScopedRepository[Capture]):
    """Reads and writes a project's captures."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, Capture)

    async def missing_covers(self, limit: int = 12) -> list[Capture]:
        """Select a bounded batch of legacy evidence across projects for background migration."""
        rows = self._coll.find({"outcome": "ok", "cover_path": None, "cover_unavailable": {"$ne": True}}).limit(limit)
        return [Capture.model_validate(row) async for row in rows]

    async def finish_cover(self, scope: ProjectScope, uid: str, path: str | None) -> None:
        """Record a completed migration or a permanently missing historical capture."""
        await self._coll.update_one(
            {**scope.filter(), "_id": uid}, {"$set": {"cover_path": path, "cover_unavailable": path is None}}
        )
