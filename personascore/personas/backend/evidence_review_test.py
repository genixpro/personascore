"""A reviewer's approval still needs retrieved quotes and adequate source diversity."""

import pytest

from personascore.personas.backend.evidence_review import ProposedFinding, SupportingQuote, checked_passages
from personascore.personas.backend.parallel_research import Passage


@pytest.mark.unit
@pytest.mark.parametrize(
    ("url", "accepted"),
    [("https://reviews.acme.example/second", False), ("https://independent.example/second", True)],
)
def test_a_group_pattern_needs_quotes_from_distinct_publishers(url: str, accepted: bool):
    first = Passage("E1", "https://engineering.acme.example/first", "", "We ran live orders in the trial.", (), None)
    second = Passage("E2", url, "", "We ran live orders before buying.", (), None)
    proposal = ProposedFinding(
        label="BUYING",
        statement="Shops run live orders during trials.",
        scope="pattern",
        evidence=[SupportingQuote(id=p.id, quote=p.text) for p in (first, second)],
    )
    assert checked_passages(proposal, {"E1": first, "E2": second}) == ((first, second) if accepted else ())
