# pyright: strict
"""The evidence shape every researched claim carries: the sources the model provider says it rests on.

Research reads the web through the model provider's own search and page tools, so the app never holds a page's
text. What it holds is what the provider reports: for each stretch of the model's answer, the pages that stretch
rests on. Code ties those reports to claims by their place in the answer, and the model is never asked to name a
source, so it cannot invent one. A claim the provider tied to no page is kept and shown as a hypothesis.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict, Field

from personascore.ontology.backend.enums import Backing, ClaimKind, EvidenceKind
from personascore.ontology.backend.ids import ClaimId, SourceId
from personascore.ontology.backend.measures import ResearchConfidence


class Source(BaseModel):
    """One page the model provider cited."""

    model_config = ConfigDict(use_enum_values=True, extra="ignore")

    id: SourceId = Field(description="The source's id within its research.")
    url: str | None = Field(
        default=None,
        description="The page's own address. None when the provider gave only a link of its own that led nowhere.",
    )
    domain: str = Field(default="", description='The site it is on, "reddit.com". Empty when not known.')
    title: str = Field(default="", description="The page's title as the provider gave it. Empty when it gave none.")
    kind: EvidenceKind = Field(default=EvidenceKind.other, description="What sort of source it is, by its site.")
    excerpts: list[str] = Field(
        default_factory=list[str],
        description="Passages of the page the provider returned with the citation. Empty when it returned none.",
    )


class Claim(BaseModel):
    """One thing research says about a persona, and the sources the provider tied to it."""

    model_config = ConfigDict(use_enum_values=True, extra="ignore")

    id: ClaimId = Field(description="The claim's id within its research.")
    kind: ClaimKind = Field(description="What the claim is about: a pain, a trigger or an objection.")
    confidence: ResearchConfidence | None = Field(
        description="Model assessment of how strongly the evidence supports this statement or estimate.",
        default=None,
        exclude_if=lambda value: value is None,
    )
    statement: str = Field(min_length=1, description="The claim, in one sentence.")
    source_ids: list[SourceId] = Field(
        default_factory=list[SourceId],
        description="The sources the provider tied to the statement, set by code. Empty for a hypothesis.",
    )


def backing_of(cited: Iterable[Source]) -> Backing:
    """How a claim with these sources is backed: first-hand if any of them is, cited if it has any, else none."""
    kinds = [source.kind for source in cited]
    if EvidenceKind.practitioner_account in kinds:
        return Backing.first_hand
    return Backing.cited if kinds else Backing.none
