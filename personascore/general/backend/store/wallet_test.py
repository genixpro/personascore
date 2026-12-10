"""Concurrent spending and redelivered purchases must reconcile to one workspace balance."""

import asyncio

import pytest

from personascore.general.backend.store.store_testing import SCOPE
from personascore.general.backend.store.wallet import BillingConflictError


@pytest.mark.component
@pytest.mark.mongo
async def test_only_one_competing_reservation_can_spend_the_last_scores(store):
    """Two jobs cannot both reserve the starter grant."""
    await store.wallet.open(SCOPE.org)

    async def reserve(key):
        return await store.wallet.post(SCOPE.org, key, "reserve", -8, project_id=SCOPE.project_id)

    results = await asyncio.gather(reserve("job_a"), reserve("job_b"), return_exceptions=True)
    assert sum(isinstance(result, BillingConflictError) for result in results) == 1
    assert (await store.wallet.open(SCOPE.org)).balance == 0


@pytest.mark.component
@pytest.mark.mongo
async def test_replayed_purchase_credits_once(store):
    """A Stripe retry preserves the same purchase and resulting balance."""
    await store.wallet.open(SCOPE.org)
    for _ in range(2):
        await store.wallet.post(SCOPE.org, "cs_test_once", "purchase", 100)
    assert (await store.wallet.open(SCOPE.org)).balance == 108


@pytest.mark.component
@pytest.mark.mongo
async def test_fractional_holds_and_refunds_are_exact_through_retries(store):
    from decimal import Decimal

    await store.wallet.open(SCOPE.org)
    hold = await store.wallet.post(SCOPE.org, "job_fraction", "reserve", Decimal("-1.125"))
    assert hold.balance == Decimal("6.875")
    for _ in range(2):
        await store.wallet.post(SCOPE.org, "settle:job_fraction", "settle", Decimal("0.375"), charged=Decimal("0.750"))
    assert (await store.wallet.open(SCOPE.org)).balance == Decimal("7.250")


@pytest.mark.unit
def test_legacy_and_fractional_records_cannot_be_confused_about_units():
    from decimal import Decimal

    from personascore.general.backend.store.wallet import Entry

    legacy = {
        "org_id": "org_demo",
        "sequence": 1,
        "key": "starter",
        "kind": "grant",
        "delta": 8,
        "balance": 8,
        "free_available": True,
    }
    loaded = Entry.from_record(legacy)
    assert loaded.balance == 8
    fractional = loaded.model_copy(update={"delta": Decimal("-0.125"), "balance": Decimal("7.875")})
    encoded = fractional.record()
    assert encoded["balance_milliscores"] == 7875
    assert "balance" not in encoded
    assert Entry.from_record(encoded).balance == Decimal("7.875")
