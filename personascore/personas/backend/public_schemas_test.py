"""The public v1 persona shapes: what an integration written against v1 receives once personas have sections."""

from __future__ import annotations

import pytest

from personascore.general.backend.store.store_testing import claim, persona, research
from personascore.ontology.backend.enums import ClaimKind, ResearchModule
from personascore.ontology.backend.psychographics import PsychographicObservation
from personascore.personas.backend import routes
from personascore.personas.backend.public_schemas import v1_detail, v1_persona
from personascore.personas.backend.schemas import PersonaDetailOut

pytestmark = pytest.mark.unit

EVERY = list(ResearchModule)
V1 = [m for m in EVERY if m != ResearchModule.psychographics]


def test_a_v1_persona_exposes_its_configured_research_modules():
    sent = v1_persona(routes.persona_out(persona(research_modules=EVERY))).model_dump()
    assert sent["research_modules"] == V1 and sent["name"] == "Head of Product"


def test_v1_research_exposes_the_completed_modules_and_all_claim_kinds():
    found = research(
        researched_modules=EVERY,
        claims=[claim(), claim("claim_2", kind=ClaimKind.tool, statement="They live in Jira.")],
    )
    p = persona(research_modules=EVERY)
    detail = PersonaDetailOut(**routes.persona_out(p, found).model_dump(), research=routes.research_out(found))
    sent = v1_detail(detail).model_dump()
    assert sent["research_modules"] == sent["research"]["researched_modules"] == V1
    assert [c["id"] for c in sent["research"]["claims"]] == ["claim_1", "claim_2"]


def test_v1_leaves_out_psychographics_which_it_never_published():
    figure = PsychographicObservation.model_validate(
        {
            "data": {
                "dimension": "attitude",
                "trait": "trust the accuracy of AI tools",
                "kind": "share",
                "value": 41,
                "population": "Product managers",
                "geography": "United States",
                "year": 2025,
                "coverage": "target",
            },
            "source_ids": ["src_1"],
        }
    )
    found = research(
        researched_modules=EVERY,
        claims=[claim(), claim("claim_2", kind=ClaimKind.psychographic, statement="They trust peers over vendors.")],
        psychographics=[figure],
    )
    p = persona(research_modules=EVERY)
    detail = PersonaDetailOut(**routes.persona_out(p, found).model_dump(), research=routes.research_out(found))
    sent = v1_detail(detail).model_dump()
    assert "psychographics" not in sent["research"]
    assert [c["kind"] for c in sent["research"]["claims"]] == ["pain"]
    assert "psychographics" not in sent["research_modules"] + sent["research"]["researched_modules"]


def test_a_v1_persona_without_research_still_has_none():
    detail = PersonaDetailOut(**routes.persona_out(persona()).model_dump(), research=None)
    assert v1_detail(detail).research is None
