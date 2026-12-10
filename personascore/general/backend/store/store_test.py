"""Verify that startup can recover from a temporarily unreachable MongoDB primary."""

from unittest.mock import AsyncMock

import pytest
from pymongo.errors import ServerSelectionTimeoutError

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_startup_finishes_indexing_after_the_primary_returns(store, monkeypatch):
    """A worker may start before its VPC route to the primary is ready."""
    monkeypatch.setattr(store.wallet, "ensure_indexes", AsyncMock(side_effect=[ServerSelectionTimeoutError(), None]))
    last_repository = AsyncMock()
    monkeypatch.setattr(store.leases, "ensure_indexes", last_repository)
    await store.ensure_indexes()
    last_repository.assert_awaited_once()


async def test_a_persistent_primary_outage_fails_startup(store, monkeypatch):
    """A sustained outage must still fail the release check."""
    missing = AsyncMock(side_effect=ServerSelectionTimeoutError())
    monkeypatch.setattr(store.wallet, "ensure_indexes", missing)
    with pytest.raises(ServerSelectionTimeoutError):
        await store.ensure_indexes()
    assert missing.await_count <= 3
