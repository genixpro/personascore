"""An operator grant uses the existing workspace wallet and is safe to retry."""

import asyncio
from uuid import uuid4

import pytest
from pydantic import ValidationError

from personascore.conftest import WORKSPACE_ID
from personascore.general.backend.api.client_testing import api_client

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_operator_can_grant_credits_once_and_workspace_members_see_the_credit(store, workspace, monkeypatch):
    from personascore.general.backend.billing.grant_credits import GrantRequest, grant_credits
    from personascore.general.backend.store.wallet import BillingConflictError

    grant = GrantRequest(workspace=WORKSPACE_ID, credits=40, reference=uuid4(), reason="Pilot support")
    first, retry = await asyncio.gather(grant_credits(store, grant), grant_credits(store, grant))
    assert first == retry
    assert first.grant_reason == "Pilot support"
    with pytest.raises(BillingConflictError):
        await grant_credits(store, grant.model_copy(update={"credits": 41}))
    with pytest.raises(BillingConflictError):
        await grant_credits(store, grant.model_copy(update={"reason": "Another reason"}))
    async with api_client(store, monkeypatch) as client:
        wallet = (await client.get(f"/api/workspaces/{WORKSPACE_ID}/billing")).json()
    assert (wallet["balance_credits"], wallet["free_research"]) == ("48", True)
    assert [(row["kind"], row["credit_change"], row["starter"]) for row in wallet["history"]] == [
        ("grant", "40", False),
        ("grant", "8", True),
    ]
    assert "Pilot support" not in str(wallet)


async def test_operator_cannot_grant_credits_to_a_missing_workspace_or_grant_nonpositive_credits(store):
    from personascore.general.backend.billing.grant_credits import GrantRequest, grant_credits
    from personascore.ontology.backend.scope import WorkspaceScope

    with pytest.raises(ValidationError):
        GrantRequest(workspace="workspace_missing", credits=0, reference=uuid4(), reason="Pilot support")
    with pytest.raises(LookupError):
        await grant_credits(
            store, GrantRequest(workspace="workspace_missing", credits=40, reference=uuid4(), reason="Pilot support")
        )
    assert await store.wallet.history(WorkspaceScope("workspace_missing")) == []
