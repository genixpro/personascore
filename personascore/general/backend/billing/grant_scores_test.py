"""An operator grant uses the existing workspace wallet and is safe to retry."""

import asyncio
from uuid import uuid4

import pytest
from pydantic import ValidationError

from personascore.conftest import ORG_ID
from personascore.general.backend.api.client_testing import api_client

pytestmark = [pytest.mark.component, pytest.mark.mongo]


async def test_operator_can_grant_scores_once_and_workspace_members_see_the_credit(store, org, monkeypatch):
    from personascore.general.backend.billing.grant_scores import GrantRequest, grant_scores
    from personascore.general.backend.store.wallet import BillingConflictError

    grant = GrantRequest(workspace=ORG_ID, scores=40, reference=uuid4(), reason="Pilot support")
    first, retry = await asyncio.gather(grant_scores(store, grant), grant_scores(store, grant))
    assert first == retry
    assert first.grant_reason == "Pilot support"
    with pytest.raises(BillingConflictError):
        await grant_scores(store, grant.model_copy(update={"scores": 41}))
    with pytest.raises(BillingConflictError):
        await grant_scores(store, grant.model_copy(update={"reason": "Another reason"}))
    async with api_client(store, monkeypatch) as client:
        wallet = (await client.get(f"/api/orgs/{ORG_ID}/billing")).json()
    assert (wallet["balance"], wallet["free_research"]) == (48, True)
    assert [(row["kind"], row["scores"], row["starter"]) for row in wallet["history"]] == [
        ("grant", 40, False),
        ("grant", 8, True),
    ]
    assert "Pilot support" not in str(wallet)


async def test_operator_cannot_grant_scores_to_a_missing_workspace_or_grant_nonpositive_scores(store):
    from personascore.general.backend.billing.grant_scores import GrantRequest, grant_scores
    from personascore.ontology.backend.scope import OrgScope

    with pytest.raises(ValidationError):
        GrantRequest(workspace="org_missing", scores=0, reference=uuid4(), reason="Pilot support")
    with pytest.raises(LookupError):
        await grant_scores(
            store, GrantRequest(workspace="org_missing", scores=40, reference=uuid4(), reason="Pilot support")
        )
    assert await store.wallet.history(OrgScope("org_missing")) == []
