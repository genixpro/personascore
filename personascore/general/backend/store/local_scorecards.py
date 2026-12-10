# pyright: strict
"""The file adapter for a workspace's immutable scorecard library."""

from __future__ import annotations

from contextlib import suppress
from typing import TYPE_CHECKING

from personascore.general.backend.store.local_records import FileRepository
from personascore.general.backend.store.scorecards import (
    CardContent,
    Scorecard,
    ScorecardLibrary,
    ScorecardRevision,
    revision_id,
)

if TYPE_CHECKING:
    from pathlib import Path

    from personascore.ontology.backend.scope import ProjectScope


class FileScorecards(FileRepository[ScorecardRevision], ScorecardLibrary):
    """Keep a readable file per revision, using its stable identity as the atomic write key."""

    def __init__(self, root: Path) -> None:
        super().__init__(root / "scorecard_revisions", ScorecardRevision)
        self._entries = FileRepository(root / "scorecards", Scorecard)

    async def insert(self, scope: ProjectScope, doc: ScorecardRevision) -> ScorecardRevision:
        """Store a revision file and reserve the scorecard's library entry."""
        revision = await super().insert(scope, doc)
        with suppress(FileExistsError):
            await self._entries.insert(
                scope,
                Scorecard(
                    id=revision.scorecard_id,
                    workspace_id=scope.workspace_id,
                    project_id=scope.project_id,
                    name=revision.name,
                    archived=revision.archived,
                    created_at=revision.created_at,
                ),
            )
        return revision

    async def current(self, scope: ProjectScope, scorecard_id: str) -> ScorecardRevision | None:
        """Return the last saved revision of this scorecard_id."""
        cards = [card for card in await self.list(scope) if card.scorecard_id == scorecard_id]
        latest = max(cards, key=lambda card: card.revision_number, default=None)
        entry = await self._entries.get(scope, scorecard_id)
        return latest.model_copy(update={"archived": entry.archived}) if latest and entry else None

    async def list_current(self, scope: ProjectScope, *, archived: bool = False) -> list[ScorecardRevision]:
        """List one current revision per scorecard_id, filtered by archive status."""
        newest: dict[str, ScorecardRevision] = {}
        for card in sorted(await self.list(scope), key=lambda item: item.revision_number):
            newest[card.scorecard_id] = card
        return [
            newest[entry.id].model_copy(update={"archived": entry.archived})
            for entry in await self._entries.list(scope)
            if entry.id in newest and entry.archived == archived
        ]

    async def revise(self, scope: ProjectScope, base: ScorecardRevision, content: CardContent) -> ScorecardRevision | None:
        """Atomically claim the next revision_number, given the revision still at its head."""
        current = await self.current(scope, base.scorecard_id)
        if current is None or current.id != base.id:
            return None
        revision_number = base.revision_number + 1
        result = ScorecardRevision(
            id=revision_id(scope, base.scorecard_id, revision_number),
            workspace_id=scope.workspace_id,
            project_id=scope.project_id,
            scorecard_id=base.scorecard_id,
            revision_number=revision_number,
            origin=base.origin,
            **content.model_dump(),
        )
        # Cooperating writers of the same next revision_number contend for the same filename.
        try:
            return await self.insert(scope, result)
        except FileExistsError:
            return None

    async def set_archived(self, scope: ProjectScope, scorecard_id: str, archived: bool) -> Scorecard | None:
        """Atomically update availability independently from the revision files."""
        entry = await self._entries.get(scope, scorecard_id)
        if entry is None or entry.archived == archived:
            return entry
        return await self._entries.replace(scope, entry, entry.model_copy(update={"archived": archived}))
