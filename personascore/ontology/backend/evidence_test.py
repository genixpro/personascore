"""The evidence shape: how a claim's backing follows from the sources tied to it."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from personascore.ontology.backend.enums import Backing, ClaimKind, EvidenceKind
from personascore.ontology.backend.evidence import Claim, Source, backing_of

pytestmark = pytest.mark.unit

FORUM = Source(id="src_1", url="https://reddit.com/r/x/1", domain="reddit.com", kind=EvidenceKind.practitioner_account)
ARTICLE = Source(id="src_2", url="https://vendor.example/blog", domain="vendor.example")


def test_a_claim_with_no_sources_has_no_backing():
    assert backing_of([]) == Backing.none


def test_a_claim_is_first_hand_as_soon_as_one_source_is():
    assert backing_of([ARTICLE, FORUM]) == Backing.first_hand


def test_a_claim_with_only_other_sources_is_cited():
    assert backing_of([ARTICLE]) == Backing.cited


def test_a_claim_starts_as_a_hypothesis_and_must_say_something():
    claim = Claim(id="claim_1", kind=ClaimKind.pain, statement="Tracking breaks without warning.")
    assert claim.source_ids == []
    with pytest.raises(ValidationError):
        Claim(id="claim_1", kind=ClaimKind.pain, statement="")


def test_ids_of_another_kind_are_refused():
    with pytest.raises(ValidationError):
        Claim(id="per_1", kind=ClaimKind.pain, statement="Tracking breaks.")
    with pytest.raises(ValidationError):
        Source(id="claim_1")
