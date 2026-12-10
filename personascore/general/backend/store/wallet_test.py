"""Concurrent spending and redelivered purchases must reconcile to one workspace balance."""

import asyncio

import pytest

from personascore.general.backend.store.store_testing import SCOPE
from personascore.general.backend.store.wallet import BillingConflictError

pytestmark = [pytest.mark.component, pytest.mark.mongo]


async def test_only_one_competing_reservation_can_spend_the_last_scores(store):
    """Two jobs cannot both reserve the starter grant."""
    await store.wallet.open(SCOPE.org)

    async def reserve(key):
        return await store.wallet.post(SCOPE.org, key, "reserve", -8, project_id=SCOPE.project_id)

    results = await asyncio.gather(reserve("job_a"), reserve("job_b"), return_exceptions=True)
    assert sum(isinstance(result, BillingConflictError) for result in results) == 1
    assert (await store.wallet.open(SCOPE.org)).balance == 0


async def test_replayed_purchase_credits_once(store):
    """A Stripe retry preserves the same purchase and resulting balance."""
    await store.wallet.open(SCOPE.org)
    for _ in range(2):
        await store.wallet.post(SCOPE.org, "cs_test_once", "purchase", 100)
    assert (await store.wallet.open(SCOPE.org)).balance == 108
