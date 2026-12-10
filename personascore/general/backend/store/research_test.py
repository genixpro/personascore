"""Persona research: its citations must resolve, its claims split into findings and hypotheses, the newest is current."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from personascore.general.backend.store import Store
from personascore.general.backend.store.store_testing import SCOPE, claim, research, source
from personascore.ontology.backend.enums import Backing, ClaimKind, EvidenceKind, ResearchModule
from personascore.ontology.backend.psychographics import PsychographicMeasure, PsychographicObservation
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sections import DEFAULT_SECTIONS


@pytest.mark.unit
def test_a_claim_may_cite_only_sources_the_research_holds():
    with pytest.raises(ValidationError, match="does not hold"):
        research(claims=[claim(source_ids=["src_missing"])])
    with pytest.raises(ValidationError, match="does not hold"):
        research(role_source_ids=["src_missing"])


@pytest.mark.unit
def test_research_written_before_sections_could_be_chosen_covers_the_default_sections():
    assert research().researched_modules == list(DEFAULT_SECTIONS)


@pytest.mark.unit
def test_research_holds_claims_only_of_the_sections_it_was_asked_for():
    asked = [ResearchModule.role, ResearchModule.tools]
    assert research(researched_modules=asked, claims=[claim(kind=ClaimKind.tool)]).researched_modules == asked
    with pytest.raises(ValidationError, match="not asked for"):
        research(researched_modules=asked, claims=[claim(kind=ClaimKind.pain)])


def trait(name: str = "Attention to Detail", source_id: str = "src_1") -> PsychographicObservation:
    data = PsychographicMeasure.model_validate(
        {
            "dimension": "work_style",
            "trait": name,
            "kind": "rating",
            "value": 4,
            "scale": {"low": 1, "high": 5},
            "population": "Accountants",
            "geography": "United States",
            "year": 2025,
            "coverage": "target",
        }
    )
    return PsychographicObservation(data=data, source_ids=[source_id])


@pytest.mark.unit
def test_psychographic_figures_need_their_section_one_per_trait_and_sources_the_research_holds():
    asked = [ResearchModule.role, ResearchModule.psychographics]
    kept = research(researched_modules=asked, claims=[claim(kind=ClaimKind.psychographic)], psychographics=[trait()])
    assert kept.psychographics == [trait()]
    with pytest.raises(ValidationError, match="psychographics section"):
        research(psychographics=[trait()])
    with pytest.raises(ValidationError, match="one figure per trait"):
        research(researched_modules=asked, claims=[], psychographics=[trait(), trait("attention to detail")])
    with pytest.raises(ValidationError, match="does not hold"):
        research(researched_modules=asked, claims=[], psychographics=[trait(source_id="src_9")])


@pytest.mark.unit
def test_ids_are_unique_within_a_research():
    with pytest.raises(ValidationError, match="unique"):
        research(sources=[source("src_1"), source("src_1")])
    with pytest.raises(ValidationError, match="unique"):
        research(claims=[claim("claim_1"), claim("claim_1")])


@pytest.mark.unit
def test_claims_without_a_source_are_hypotheses_and_never_findings():
    found = research()
    assert [c.id for c in found.findings] == ["claim_1"]
    assert [c.id for c in found.hypotheses] == ["claim_2"]
    assert found.backing(found.claims[1]) == Backing.none


@pytest.mark.unit
def test_a_claim_s_backing_follows_the_kinds_of_its_sources():
    article = source("src_2", url="https://vendor.example/blog", domain="vendor.example", kind=EvidenceKind.other)
    found = research(
        sources=[source("src_1"), article],
        claims=[claim("claim_1", source_ids=["src_2", "src_1"]), claim("claim_2", source_ids=["src_2"])],
    )
    assert [s.id for s in found.sources_of(found.claims[0])] == ["src_2", "src_1"], "in the claim's own order"
    assert [found.backing(c) for c in found.claims] == [Backing.first_hand, Backing.cited]


@pytest.mark.record_store
@pytest.mark.component
async def test_the_newest_research_is_the_persona_s_current_one(store: Store):
    def at(hour: int) -> datetime:
        return datetime(2026, 3, 5, hour, tzinfo=UTC)

    await store.research.insert(SCOPE, research("res_old", created_at=at(9)))
    await store.research.insert(SCOPE, research("res_new", created_at=at(11)))
    await store.research.insert(SCOPE, research("res_other", persona_id="per_2", created_at=at(10)))
    latest = await store.research.latest_for(SCOPE, "per_1")
    assert latest is not None and latest.id == "res_new"
    assert await store.research.latest_for(SCOPE, "per_never") is None
    by_persona = await store.research.latest_by_persona(SCOPE)
    assert {pid: r.id for pid, r in by_persona.items()} == {"per_1": "res_new", "per_2": "res_other"}


@pytest.mark.record_store
@pytest.mark.component
async def test_research_is_invisible_from_another_project(store: Store):
    await store.research.insert(SCOPE, research())
    other = ProjectScope(workspace_id=SCOPE.workspace_id, project_id="proj_other")
    assert await store.research.latest_for(other, "per_1") is None
    assert await store.research.latest_by_persona(other) == {}
