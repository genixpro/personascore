"""Scorecard templates: the first-impression card's fixed shape, and that a persona's card is written only once."""

from __future__ import annotations

import pytest

from personascore.general.backend.store import Store
from personascore.general.backend.store.store_testing import SCOPE, persona
from personascore.ontology.backend.enums import CardTemplate
from personascore.scorecards.backend.templates import VISITS, ensure_card, template_criteria


@pytest.mark.unit
def test_every_template_says_what_the_visit_is():
    assert set(VISITS) == set(CardTemplate)


@pytest.mark.unit
def test_the_first_impression_card_asks_five_fixed_questions_weighted_to_100():
    criteria = template_criteria(CardTemplate.first_impression)
    assert [c.id for c in criteria] == ["relevance", "promise", "proof", "objections", "next_step"]
    assert sum(c.weight for c in criteria) == 100
    for c in criteria:
        assert [a.score for a in c.anchors] == [0, 10, 20, 30, 40, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100], (
            f"{c.id} is anchored along the whole scale"
        )
        assert 2 <= len(c.title.split()) <= 6 and "?" not in c.title


@pytest.mark.unit
def test_a_card_s_criteria_are_its_own_copies():
    first = template_criteria(CardTemplate.first_impression)
    first[0].anchors[0].text = "Edited by a user."
    assert template_criteria(CardTemplate.first_impression)[0].anchors[0].text != "Edited by a user."


@pytest.mark.record_store
@pytest.mark.component
async def test_a_persona_s_card_is_written_once_and_reused(store: Store):
    who = persona("per_1")
    card = await ensure_card(store, SCOPE, who, CardTemplate.first_impression)
    assert (card.authoring_source.persona_ids, card.template, len(card.criteria)) == (
        ["per_1"],
        CardTemplate.first_impression,
        5,
    )
    again = await ensure_card(store, SCOPE, who, CardTemplate.first_impression)
    assert again.id == card.id
    assert await store.scorecards.count(SCOPE) == 1
    other = await ensure_card(store, SCOPE, persona("per_2"), CardTemplate.first_impression)
    assert other.id != card.id
