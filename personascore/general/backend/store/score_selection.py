# pyright: strict
"""Resolve the exact same card revisions when quoting and starting a scoring run."""

from personascore.general.backend.store.score_runs import MAX_RUN_CARDS
from personascore.general.backend.store.scorecards import ScorecardRevision
from personascore.general.backend.store.store import Store
from personascore.ontology.backend.scope import ProjectScope


class ScoreSelectionError(ValueError):
    """A selection that cannot be quoted or run."""


async def select_scorecards(store: Store, scope: ProjectScope, ids: list[str]) -> list[ScorecardRevision]:
    """Require distinct, current cards from this project and preserve their order."""
    if not 1 <= len(ids) <= MAX_RUN_CARDS:
        raise ScoreSelectionError(f"Choose between 1 and {MAX_RUN_CARDS} scorecards.")
    if len(set(ids)) != len(ids):
        raise ScoreSelectionError("Choose each scorecard only once.")
    current = {card.id: card for card in await store.scorecards.list_current(scope)}
    if any(card_id not in current for card_id in ids):
        raise ScoreSelectionError("A scorecard is unavailable or has a newer revision. Refresh your selection.")
    return [current[card_id] for card_id in ids]
