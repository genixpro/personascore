"""Existing records receive stable names through a resumable, creation-ordered scan."""

from datetime import UTC, datetime

import pytest

from personascore.general.backend.store.sid_backfill import backfill
from personascore.general.backend.store.store_testing import SCOPE, persona
from personascore.ontology.backend.sids import SidKind

pytestmark = [pytest.mark.integration, pytest.mark.mongo]


async def test_dry_run_leaves_legacy_rows_untouched_and_apply_preserves_creation_order(store):
    """A repeatable backfill names older rows first and a second run allocates nothing."""
    first = persona("per_z", created_at=datetime(2026, 1, 1, tzinfo=UTC))
    second = persona("per_a", created_at=datetime(2026, 1, 2, tzinfo=UTC))
    await store.db["personas"].insert_many([second.to_mongo(), first.to_mongo()])

    assert (await backfill(store.db))["persona"] == 2
    assert await store.sids.name(SCOPE, SidKind.persona, first.id) is None
    assert (await backfill(store.db, apply=True))["persona"] == 2
    assert await store.sids.name(SCOPE, SidKind.persona, first.id) == "head-of-product"
    assert await store.sids.name(SCOPE, SidKind.persona, second.id) == "head-of-product-2"
    assert not any((await backfill(store.db, apply=True)).values())
