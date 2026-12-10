"""SID reservations remain unique across races and isolated across tenants."""

import asyncio

import pytest

from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.sids import SidKind

pytestmark = [pytest.mark.integration, pytest.mark.record_store]


async def test_duplicate_labels_allocate_once_per_target_and_scope(store):
    """A retry retains its original name, and a different project can use the same name."""
    await store.sids.ensure_indexes()
    scope = ProjectScope("workspace_demo", "proj_demo")
    other = ProjectScope("workspace_other", "proj_other")

    async def reserve(target):
        return await store.sids.reserve(scope, SidKind.persona, target, "Head of Product")

    first, retry, second = await asyncio.gather(reserve("per_one"), reserve("per_one"), reserve("per_two"))
    assert first == retry
    assert {first, second} == {"head-of-product", "head-of-product-2"}
    assert await store.sids.resolve(other, SidKind.persona, first) is None
    assert await store.sids.reserve(other, SidKind.persona, "per_other", "Head of Product") == "head-of-product"
    assert await store.sids.reserve(scope, SidKind.persona, "per_one", "New title") == first


async def test_scorecard_revision_names_keep_historical_rubrics_addressable(store):
    """A stable reference follows the scorecard_id and its pinned form retains the exact revision."""
    from personascore.general.backend.store.references import reference, target
    from personascore.general.backend.store.store_testing import SCOPE, scorecard

    old = await store.scorecards.insert(SCOPE, scorecard(name="Homepage review"))
    current = await store.scorecards.revise(SCOPE, old, old.content().model_copy(update={"name": "Renamed"}))
    assert current is not None
    assert await reference(store, SCOPE, SidKind.scorecard, old.id) == "scorecard:homepage-review@1"
    assert await reference(store, SCOPE, SidKind.scorecard, current.id) == "scorecard:homepage-review@2"
    assert await target(store, SCOPE, SidKind.scorecard, "scorecard:homepage-review") == current.id
    assert await target(store, SCOPE, SidKind.scorecard, "scorecard:homepage-review@1") == old.id
