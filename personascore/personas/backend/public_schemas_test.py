"""The public v1 persona shapes: what an integration written against v1 receives once personas have sections."""

from __future__ import annotations

import pytest

from personascore.general.backend.store.store_testing import claim, persona, research
from personascore.ontology.backend.enums import ClaimKind, ResearchSection
from personascore.personas.backend import routes
from personascore.personas.backend.public_schemas import v1_detail, v1_persona
from personascore.personas.backend.schemas import PersonaDetailOut

pytestmark = pytest.mark.unit

EVERY = list(ResearchSection)


def test_a_v1_persona_carries_no_sections_field():
    sent = v1_persona(routes.persona_out(persona(sections=EVERY))).model_dump()
    assert "sections" not in sent and sent["name"] == "Head of Product"


def test_v1_research_keeps_only_the_kinds_of_claim_v1_publishes():
    """A kind a v1 client cannot know is left out rather than sent to break its parsing."""
    found = research(
        sections=EVERY,
        claims=[claim(), claim("claim_2", kind=ClaimKind.tool, statement="They live in Jira.")],
    )
    p = persona(sections=EVERY)
    detail = PersonaDetailOut(**routes.persona_out(p, found).model_dump(), research=routes.research_out(found))
    sent = v1_detail(detail).model_dump()
    assert "sections" not in sent and "sections" not in sent["research"]
    assert [c["id"] for c in sent["research"]["claims"]] == ["claim_1"]


def test_a_v1_persona_without_research_still_has_none():
    detail = PersonaDetailOut(**routes.persona_out(persona()).model_dump(), research=None)
    assert v1_detail(detail).research is None
