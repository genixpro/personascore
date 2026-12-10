# pyright: strict
"""An optimization's arithmetic: every total, average, range and ranking, done by code (AGENTS.md).

The judge gives whole-number scores per question and nothing else. From those:
- a grading's total is the questions' scores averaged by the scorecard's weights (`total_of`);
- a candidate's score in one check is the plain mean of its scorecards' totals (`check_score`);
- a candidate's score is the mean of its checks, and its range their spread (`summary`).

Judges' grades vary between askings by about as much as real differences between two pieces of content
(docs/design/phase0-results.md), so a difference only counts as real when the two ranges do not overlap
(`beyond_noise`), the same deliberately strict rule Improve's revision review uses.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from personascore.general.backend.store.optimizations import Candidate, CandidateEvaluation, PinnedScorecardRevision
from personascore.general.backend.store.scorecards import ScorecardRevision


def total_of(card: ScorecardRevision, scores: Mapping[str, int]) -> float:
    """One grading's total with a card: its questions' scores averaged by their weights, on the 0 to 100 scale."""
    return round(sum(scores[c.id] * c.weight for c in card.criteria) / sum(c.weight for c in card.criteria), 1)


def check_score(cards: Sequence[PinnedScorecardRevision], gradings: Sequence[CandidateEvaluation]) -> float | None:
    """A candidate's score from one check's gradings, or None when a scorecard has no usable grading in it.

    A scorecard that gave no usable answer leaves the candidate unscored rather than scored on the others alone: a
    candidate must not rank higher because the card that would have marked it down fell silent.
    """
    totals: list[float] = []
    for card in cards:
        # One grading per card in a check; were there ever two, the first stands.
        mine = next((g.score for g in gradings if g.scorecard_revision_id == card.scorecard_revision_id), None)
        if mine is None:
            return None
        totals.append(mine)
    return round(sum(totals) / len(totals), 1) if totals else None


def summary(check_scores: Sequence[float]) -> tuple[float, float, float] | None:
    """A candidate's score, lowest check and highest check; None when no check produced a score."""
    if not check_scores:
        return None
    return round(sum(check_scores) / len(check_scores), 1), min(check_scores), max(check_scores)


def ranked(candidates: Sequence[Candidate]) -> list[Candidate]:
    """The scored candidates, best first. Equal scores keep the order they were written in, so the earlier wins."""
    scored = [c for c in candidates if c.score is not None]
    return sorted(scored, key=lambda c: -(c.score or 0))


def beyond_noise(a: Candidate, b: Candidate) -> bool:
    """Whether two scored candidates differ by more than their ranges: the ranges do not overlap."""
    if a.low is None or a.high is None or b.low is None or b.high is None:
        return False
    return a.low > b.high or b.low > a.high
