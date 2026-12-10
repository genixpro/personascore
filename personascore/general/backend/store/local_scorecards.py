# pyright: strict
"""The file adapter for a workspace's immutable scorecard library."""

from __future__ import annotations

from typing import TYPE_CHECKING

from personascore.general.backend.store.local_records import FileRepository
from personascore.general.backend.store.scorecards import CardContent, Scorecard, ScorecardLibrary, revision_id

if TYPE_CHECKING:
    from pathlib import Path

    from personascore.ontology.backend.scope import ProjectScope


class FileScorecards(FileRepository[Scorecard], ScorecardLibrary):
    """Keep a readable file per revision, using its stable identity as the atomic write key."""

    def __init__(self, root: Path) -> None:
        super().__init__(root, Scorecard)

    async def current(self, scope: ProjectScope, lineage: str) -> Scorecard | None:
        """Return the last saved revision of this lineage."""
        cards = [card for card in await self.list(scope) if card.lineage == lineage]
        return max(cards, key=lambda card: card.version, default=None)

    async def list_current(self, scope: ProjectScope, *, archived: bool = False) -> list[Scorecard]:
        """List one current revision per lineage, filtered by archive status."""
        newest: dict[str, Scorecard] = {}
        for card in sorted(await self.list(scope), key=lambda item: item.version):
            newest[card.lineage] = card
        return [card for card in newest.values() if card.archived == archived]

    async def revise(self, scope: ProjectScope, base: Scorecard, content: CardContent) -> Scorecard | None:
        """Atomically claim the next version, given the revision still at its head."""
        current = await self.current(scope, base.lineage)
        if current != base:
            return None
        version = base.version + 1
        result = Scorecard(
            id=revision_id(scope, base.lineage, version),
            org_id=scope.org_id,
            project_id=scope.project_id,
            lineage=base.lineage,
            version=version,
            origin=base.origin,
            **content.model_dump(),
        )
        # Cooperating writers of the same next version contend for the same filename.
        try:
            return await self.insert(scope, result)
        except FileExistsError:
            return None
