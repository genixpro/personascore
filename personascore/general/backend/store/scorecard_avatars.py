# pyright: strict
"""Scorecard avatars: the `ScorecardAvatar` model and its repository, `store.scorecard_avatars`.

An avatar is the small icon that makes one scorecard easy to pick out in the library
(scorecards/backend/avatars.py draws it). It is kept apart from the `scorecards` collection for two reasons. A
scorecard document is one immutable revision, and the avatar arrives later, from a job. And the avatar belongs to
the whole card, not to a revision: every revision of a lineage shows the same picture, including ones saved while
the picture was still being drawn.

A lineage has at most one avatar, for good. Its id is derived from the lineage, so two workers that finish the same
card's avatar aim at one document and the first to arrive is the one kept (`keep`).
"""

from __future__ import annotations

from typing import Annotated
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field

from personascore.general.backend.llm.artwork import THUMBNAIL_MAX_LENGTH, THUMBNAIL_PATTERN
from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.ids import JobId, ScorecardLineageId, id_pattern
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import StoredId

COLLECTION = "scorecard_avatars"


class ScorecardAvatar(ProjectDocument):
    """The picture one scorecard is recognised by. `created_at` is when it was drawn."""

    id: Annotated[StoredId, id_pattern("sca")] = Field(
        description="The avatar's id, derived from its lineage and stored as MongoDB's `_id`."
    )
    lineage: ScorecardLineageId = Field(description="The scorecard it belongs to: every revision shows it.")
    subject: str = Field(
        min_length=1,
        max_length=200,
        description="The object that was drawn, in words, so the project's later avatars can choose a different one.",
    )
    image: str = Field(
        pattern=THUMBNAIL_PATTERN,
        max_length=THUMBNAIL_MAX_LENGTH,
        description="The icon as a small square WebP data address, written by our own encoder.",
    )
    job_id: JobId = Field(description="The job that drew it, which carries its cost.")
    model: str = Field(description="The image model that drew it.")
    created_by: str = Field(description="The uid of the user whose visit or new card asked for it.")


class ScorecardAvatarRepository(ScopedRepository[ScorecardAvatar]):
    """Reads and writes a project's scorecard avatars. The scoped index serves every query here."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, ScorecardAvatar)

    @staticmethod
    def avatar_id(scope: ProjectScope, lineage: str) -> str:
        """The one id a lineage's avatar can have, so racing writers contend for a single primary key."""
        return f"sca_{uuid5(NAMESPACE_URL, f'{scope.org_id}/{scope.project_id}/{lineage}/avatar').hex}"

    async def keep(self, scope: ProjectScope, avatar: ScorecardAvatar) -> ScorecardAvatar:
        """Store the lineage's avatar unless it already has one, and return the one it now has.

        Raises ValueError for an avatar whose id is not the one derived from its lineage, which would let a card
        have two.
        """
        if avatar.id != self.avatar_id(scope, avatar.lineage):
            raise ValueError(f"{avatar.id} is not the avatar id of {avatar.lineage}")
        return await self.insert_once(scope, avatar)

    async def for_lineage(self, scope: ProjectScope, lineage: str) -> ScorecardAvatar | None:
        """The scorecard's avatar, or None if it has none yet or is not in the scope's project."""
        return await self.get(scope, self.avatar_id(scope, lineage))

    async def by_lineage(self, scope: ProjectScope) -> dict[str, ScorecardAvatar]:
        """Every avatar in the project, by the lineage of the scorecard it belongs to: one read for a library."""
        return {avatar.lineage: avatar for avatar in await self.list(scope)}
