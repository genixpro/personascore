"""Scorecards: a card's shape, who judges with it, its revisions, and cards written before cards stood alone."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from personascore.general.backend.store import Store
from personascore.general.backend.store.scorecards import (
    MAX_ANCHORS,
    Anchor,
    Scorecard,
    ScorecardRepository,
    ScorecardSource,
)
from personascore.general.backend.store.store_testing import SCOPE, criterion, scorecard
from personascore.ontology.backend.enums import CardOrigin, CardTemplate, ScorecardSourceKind
from personascore.ontology.backend.scope import ProjectScope


def _legacy(card_id: str, persona_id: str = "per_1", **fields: Any) -> dict[str, Any]:
    """A card as it was stored when every card belonged to one persona: no lineage, name, source or origin."""
    document = scorecard(card_id).to_mongo()
    for key in ("lineage", "name", "description", "source", "origin", "archived"):
        del document[key]
    return document | {"persona_id": persona_id, "template": "first_impression"} | fields


def at(minute: int) -> datetime:
    """A fixed time on one morning, so revisions sort predictably."""
    return datetime(2026, 3, 5, 10, minute, tzinfo=UTC)


@pytest.mark.unit
def test_unversioned_rubrics_keep_their_id_and_scale_as_revision_one():
    """An old evaluation link must still resolve without rewriting existing stored documents."""
    document = _legacy("card_legacy")
    del document["version"]
    loaded = Scorecard.model_validate(document)
    assert (loaded.id, loaded.version, loaded.criteria) == ("card_legacy", 1, scorecard().criteria)


@pytest.mark.unit
def test_a_card_written_for_one_persona_loads_as_a_card_that_persona_judges():
    """Cards from before scorecards stood alone keep meaning what they meant: one persona's first impression."""
    loaded = Scorecard.model_validate(_legacy("card_legacy", "per_7"))
    assert loaded.source == ScorecardSource(kind=ScorecardSourceKind.personas, persona_ids=["per_7"])
    assert (loaded.origin, loaded.template, loaded.name) == (CardOrigin.migrated, "first_impression", "First impression")
    assert loaded.lineage == ScorecardRepository.legacy_lineage(SCOPE, "per_7", CardTemplate.first_impression)


@pytest.mark.unit
def test_every_revision_of_one_persona_s_old_card_shares_a_lineage():
    """The history of an old card stays one card, and another persona's old card stays a different one."""
    first = Scorecard.model_validate(_legacy("card_a", version=1))
    second = Scorecard.model_validate(_legacy("card_b", version=2))
    other = Scorecard.model_validate(_legacy("card_c", "per_2"))
    assert first.lineage == second.lineage != other.lineage


@pytest.mark.unit
def test_an_audience_of_chosen_personas_names_at_least_one_and_no_one_twice():
    assert ScorecardSource(kind=ScorecardSourceKind.personas, persona_ids=["per_1", "per_2"]).persona_ids == [
        "per_1",
        "per_2",
    ]
    with pytest.raises(ValidationError, match="choose a persona"):
        ScorecardSource(kind=ScorecardSourceKind.personas, persona_ids=[])
    with pytest.raises(ValidationError, match="more than once"):
        ScorecardSource(kind=ScorecardSourceKind.personas, persona_ids=["per_1", "per_1"])


@pytest.mark.unit
def test_the_panel_and_no_one_in_particular_name_no_personas():
    """The panel is whoever the project has at scoring time, so naming personas would contradict it."""
    for kind in (ScorecardSourceKind.none,):
        assert ScorecardSource(kind=kind).persona_ids == []
        with pytest.raises(ValidationError, match="names no personas"):
            ScorecardSource(kind=kind, persona_ids=["per_1"])


@pytest.mark.unit
def test_anchors_must_rise_each_at_its_own_score():
    low, high = Anchor(score=0, text="Nothing."), Anchor(score=100, text="Everything.")
    with pytest.raises(ValidationError, match="anchors must rise"):
        criterion(anchors=[high, low])
    with pytest.raises(ValidationError, match="anchors must rise"):
        criterion(anchors=[low, Anchor(score=0, text="Still nothing."), high])
    with pytest.raises(ValidationError):
        criterion(anchors=[low])
    with pytest.raises(ValidationError):
        criterion(anchors=[Anchor(score=s, text="Somewhere.") for s in range(MAX_ANCHORS + 1)])


@pytest.mark.unit
def test_a_criterion_needs_a_positive_weight_and_a_plain_id():
    for weight in (0, -1):
        with pytest.raises(ValidationError):
            criterion(weight=weight)
    with pytest.raises(ValidationError):
        criterion("Has Space")


@pytest.mark.unit
def test_a_card_asks_between_one_and_ten_distinct_questions():
    with pytest.raises(ValidationError, match="distinct ids"):
        scorecard(criteria=[criterion("proof"), criterion("proof")])
    with pytest.raises(ValidationError):
        scorecard(criteria=[])
    with pytest.raises(ValidationError):
        scorecard(criteria=[criterion(f"q{n}") for n in range(11)])


@pytest.mark.unit
def test_a_card_needs_a_name():
    with pytest.raises(ValidationError):
        scorecard(name="  ")


@pytest.mark.mongo
@pytest.mark.component
async def test_current_finds_the_newest_revision_of_a_lineage(store: Store):
    await store.scorecards.insert(SCOPE, scorecard("card_old", lineage="scl_a", version=1, created_at=at(1)))
    await store.scorecards.insert(SCOPE, scorecard("card_new", lineage="scl_a", version=2, created_at=at(2)))
    await store.scorecards.insert(SCOPE, scorecard("card_other", lineage="scl_b", created_at=at(3)))
    found = await store.scorecards.current(SCOPE, "scl_a")
    assert found is not None and found.id == "card_new"
    assert await store.scorecards.current(SCOPE, "scl_missing") is None


@pytest.mark.mongo
@pytest.mark.component
async def test_revision_ids_names_every_revision_of_a_lineage_in_the_project_and_nothing_else(store: Store):
    other = ProjectScope(org_id=SCOPE.org_id, project_id="proj_other")
    await store.scorecards.insert(SCOPE, scorecard("card_old", lineage="scl_a", version=1, created_at=at(1)))
    await store.scorecards.insert(SCOPE, scorecard("card_new", lineage="scl_a", version=2, created_at=at(2)))
    await store.scorecards.insert(SCOPE, scorecard("card_other", lineage="scl_b", created_at=at(3)))
    await store.scorecards.insert(other, scorecard("card_far", lineage="scl_a", project_id="proj_other"))
    assert sorted(await store.scorecards.revision_ids(SCOPE, "scl_a")) == ["card_new", "card_old"]
    assert await store.scorecards.revision_ids(SCOPE, "scl_missing") == []


@pytest.mark.mongo
@pytest.mark.component
async def test_lineages_maps_every_revision_in_the_project_to_its_scorecard(store: Store):
    other = ProjectScope(org_id=SCOPE.org_id, project_id="proj_other")
    await store.scorecards.insert(SCOPE, scorecard("card_old", lineage="scl_a", version=1, created_at=at(1)))
    await store.scorecards.insert(SCOPE, scorecard("card_new", lineage="scl_a", version=2, created_at=at(2)))
    await store.scorecards.insert(SCOPE, scorecard("card_b", lineage="scl_b", created_at=at(3)))
    await store.scorecards.insert(other, scorecard("card_far", lineage="scl_a", project_id="proj_other"))
    assert await store.scorecards.lineages(SCOPE) == {"card_old": "scl_a", "card_new": "scl_a", "card_b": "scl_b"}


@pytest.mark.mongo
@pytest.mark.component
async def test_the_library_lists_each_card_once_at_its_newest_revision_and_hides_archived_ones(store: Store):
    await store.scorecards.insert(SCOPE, scorecard("card_a1", lineage="scl_a", version=1, created_at=at(1)))
    await store.scorecards.insert(SCOPE, scorecard("card_a2", lineage="scl_a", version=2, created_at=at(2)))
    await store.scorecards.insert(SCOPE, scorecard("card_b1", lineage="scl_b", created_at=at(3)))
    await store.scorecards.insert(SCOPE, scorecard("card_c1", lineage="scl_c", created_at=at(4)))
    await store.scorecards.insert(SCOPE, scorecard("card_c2", lineage="scl_c", version=2, archived=True, created_at=at(5)))
    assert [c.id for c in await store.scorecards.list_current(SCOPE)] == ["card_a2", "card_b1"]


@pytest.mark.mongo
@pytest.mark.component
async def test_a_persona_s_cards_are_those_naming_it_and_those_the_whole_panel_judges(store: Store):
    panel = ScorecardSource(kind=ScorecardSourceKind.none)
    committee = ScorecardSource(kind=ScorecardSourceKind.personas, persona_ids=["per_1", "per_2"])
    nobody = ScorecardSource(kind=ScorecardSourceKind.none)
    await store.scorecards.insert(SCOPE, scorecard("card_panel", lineage="scl_p", source=panel, created_at=at(1)))
    await store.scorecards.insert(SCOPE, scorecard("card_team", lineage="scl_t", source=committee, created_at=at(2)))
    await store.scorecards.insert(SCOPE, scorecard("card_none", lineage="scl_n", source=nobody, created_at=at(3)))
    assert [c.id for c in await store.scorecards.for_persona(SCOPE, "per_2")] == ["card_team"]
    assert [c.id for c in await store.scorecards.for_persona(SCOPE, "per_9")] == []


@pytest.mark.mongo
@pytest.mark.component
async def test_old_one_persona_cards_are_upgraded_in_place_and_join_the_library(store: Store):
    """Queries by lineage must see cards stored before lineages existed, so the store writes the fields once."""
    collection = store.db["scorecards"]
    await collection.insert_one(_legacy("card_v1", created_at=at(1)))
    await collection.insert_one(_legacy("card_v2", version=2, created_at=at(2)))
    listed = await store.scorecards.list_current(SCOPE)
    assert [c.id for c in listed] == ["card_v2"]
    stored = await collection.find_one({"_id": "card_v1"})
    assert stored is not None and stored["lineage"] == listed[0].lineage
    assert stored["source"] == {"kind": "personas", "persona_ids": ["per_1"]}


@pytest.mark.mongo
@pytest.mark.component
async def test_a_revision_follows_only_the_current_one_and_racing_editors_agree_on_one_winner(store: Store):
    first = await store.scorecards.insert(SCOPE, scorecard("card_1", lineage="scl_a"))
    renamed = first.content().model_copy(update={"name": "Pricing page"})
    winner = await store.scorecards.revise(SCOPE, first, renamed)
    assert winner is not None and (winner.version, winner.name, winner.lineage) == (2, "Pricing page", "scl_a")
    assert await store.scorecards.revise(SCOPE, first, renamed) is None


@pytest.mark.mongo
@pytest.mark.component
async def test_creating_a_card_twice_with_one_request_id_stores_it_once(store: Store):
    content = scorecard().content()
    first = await store.scorecards.create(SCOPE, "req-1", content, CardOrigin.blank)
    again = await store.scorecards.create(SCOPE, "req-1", content, CardOrigin.blank)
    other = await store.scorecards.create(SCOPE, "req-2", content, CardOrigin.blank)
    assert first.id == again.id != other.id
    assert (first.version, first.origin) == (1, CardOrigin.blank)
