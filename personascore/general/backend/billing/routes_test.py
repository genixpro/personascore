"""Sandbox billing endpoints enforce membership, prepaid balances and authenticated fulfillment.

Billing always runs. Without Stripe keys, as in a fresh local checkout, the wallet, its starter grant and quotes
still work; only buying scores is refused, plainly.
"""

from uuid import UUID

import pytest

from personascore.conftest import PROJECT_ID, WORKSPACE_ID
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.config import Settings
from personascore.general.backend.store.personas import draft_persona_id
from personascore.general.backend.store.store_testing import SCOPE, scorecard
from personascore.ontology.backend.scope import ProjectScope

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_foreign_workspace_and_project_cannot_be_quoted_or_funded(store, project, monkeypatch):
    """All user-facing billing routes use the existing membership boundary."""
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.get(f"/api/workspaces/{WORKSPACE_ID}/billing")).status_code == 404
        assert (
            await client.post(f"/api/workspaces/{WORKSPACE_ID}/billing/checkout", json={"pack": "small"})
        ).status_code == 404
        assert (
            await client.post(f"/api/projects/{PROJECT_ID}/billing/quote", json={"pricing_target": {"kind": "score_run"}})
        ).status_code == 404


async def test_without_stripe_keys_the_wallet_and_quotes_work_and_buying_is_refused_plainly(store, project, monkeypatch):
    """A local checkout has no Stripe keys: pricing and the starter grant must not depend on them."""
    await store.scorecards.insert(SCOPE, scorecard("card_quote"))
    async with api_client(store, monkeypatch) as client:
        wallet = (await client.get(f"/api/workspaces/{WORKSPACE_ID}/billing")).json()
        assert (wallet["balance_credits"], wallet["checkout_mode"]) == ("8", "disabled")
        assert wallet["packs"][0]["credits"] == "100"
        quoted = await client.post(
            f"/api/projects/{PROJECT_ID}/billing/quote",
            json={"pricing_target": {"kind": "score_run"}, "scorecard_revision_ids": ["card_quote"]},
        )
        assert (quoted.status_code, quoted.json()["shortfall_credits"]) == (200, "0"), quoted.text
        checkout = await client.post(f"/api/workspaces/{WORKSPACE_ID}/billing/checkout", json={"pack": "small"})
        assert (checkout.status_code, checkout.json()["detail"]) == (
            503,
            "Credit purchases are unavailable.",
        )
        assert (await client.post("/api/billing/stripe/webhook", content=b"{}")).status_code == 503


async def test_workspace_receives_its_trial_once(store, project, monkeypatch):
    """Returning to the billing screen never grants another trial."""
    async with api_client(store, monkeypatch) as client:
        for _ in range(2):
            response = await client.get(f"/api/workspaces/{WORKSPACE_ID}/billing")
            assert response.status_code == 200
            assert response.json()["balance_credits"] == "8"
            assert len(response.json()["history"]) == 1


async def test_the_history_shows_a_settled_job_once_with_its_project_name(store, project, monkeypatch):
    """The wallet route serves the grouped history, not the ledger's reservation and settlement entries."""
    from personascore.general.backend.billing.usage import reserve, settle

    quote = await reserve(store, Settings(), SCOPE, "research", "per_gone", tier="standard", quote_id=None)
    await settle(store, SCOPE, quote.job_id)
    async with api_client(store, monkeypatch) as client:
        history = (await client.get(f"/api/workspaces/{WORKSPACE_ID}/billing")).json()["history"]
    assert [(row["kind"], row["project_name"], row["settled"]) for row in history] == [
        ("job", "Acme onboarding", True),
        ("grant", None, True),
    ]


@pytest.mark.parametrize("live", [False, True])
async def test_only_matching_paid_signed_session_credits_the_workspace(store, project, monkeypatch, live):
    """A return, invalid signature, unpaid session and mismatched amount cannot fund a wallet."""
    import hashlib
    import hmac
    import json
    import time
    from types import SimpleNamespace

    from personascore.general.backend.billing import routes

    mode = "live" if live else "test"
    settings = Settings(
        stripe_mode=mode,
        stripe_secret_key=f"sk_{mode}_local",
        stripe_webhook_secret="whsec_fixture",
        checkout_return_origin="https://app.example",
    )
    session_id = f"cs_{mode}_fixture"
    created = {}

    async def create_async(*, params, options):
        created.update(params)
        return SimpleNamespace(livemode=live, url="https://checkout.stripe.test/local", id=session_id)

    sessions = SimpleNamespace(create_async=create_async)
    monkeypatch.setattr(
        routes.stripe,
        "StripeClient",
        lambda key: SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(sessions=sessions))),
    )
    async with api_client(store, monkeypatch, settings=settings) as client:
        root = f"/api/workspaces/{WORKSPACE_ID}/billing"
        selection = {"pack": "small", "request_id": "ff929ed5-ddc6-4094-925e-03cffeb10c6d"}
        checkout = await client.post(root + "/checkout", json=selection)
        assert checkout.status_code == 200
        price = created["line_items"][0]["price_data"]
        assert price["unit_amount"] == 500
        assert ("sandbox" in price["product_data"]["name"]) is not live
        if live:
            assert created["adaptive_pricing"] == {"enabled": False}
        intent = created["client_reference_id"]
        assert (await client.post(root + "/checkout", json=selection)).status_code == 200
        assert created["client_reference_id"] == intent
        wallet = (await client.get(root, params={"purchase": intent})).json()
        assert (wallet["confirmed"], wallet["checkout_mode"]) == (False, mode)

        async def deliver(*, paid=True, cents=500, signed=True, event_live=live, session_live=live, unrelated=False):
            session = {
                "id": session_id,
                "object": "checkout.session",
                "mode": "payment",
                "livemode": session_live,
                "amount_total": cents,
                "currency": "usd",
                "client_reference_id": None if unrelated else intent,
                "metadata": {} if unrelated else created["metadata"],
                "payment_status": "paid" if paid else "unpaid",
            }
            body = json.dumps(
                {
                    "id": "evt_demo",
                    "object": "event",
                    "type": "checkout.session.completed",
                    "livemode": event_live,
                    "data": {"object": session},
                }
            )
            stamp = int(time.time())
            digest = hmac.new(b"whsec_fixture", f"{stamp}.{body}".encode(), hashlib.sha256).hexdigest()
            return await client.post(
                "/api/billing/stripe/webhook",
                content=body,
                headers={"stripe-signature": f"t={stamp},v1={digest}" if signed else ""},
            )

        assert (await deliver(signed=False)).status_code == 400
        assert (await deliver(event_live=not live)).status_code == 400
        if live:
            assert (await deliver(unrelated=True)).status_code == 204
        assert (await deliver(session_live=not live)).status_code == 409
        assert (await deliver(paid=False)).status_code == 204
        assert (await deliver(cents=1)).status_code == 409
        assert (await client.get(root)).json()["balance_credits"] == "8"
        for _ in range(2):
            assert (await deliver()).status_code == 204
        result = (await client.get(root, params={"purchase": intent})).json()
        assert result["confirmed"] and result["balance_credits"] == "108"


@pytest.mark.parametrize(
    ("mode", "key", "origin"),
    [
        ("test", "sk_live_fixture", "https://app.example"),
        ("live", "sk_test_fixture", "https://app.example"),
        ("live", "sk_live_fixture", "http://app.example"),
    ],
)
async def test_mismatched_mode_or_insecure_live_origin_disables_checkout(store, workspace, monkeypatch, mode, key, origin):
    settings = Settings(
        stripe_mode=mode, stripe_secret_key=key, stripe_webhook_secret="whsec_fixture", checkout_return_origin=origin
    )
    async with api_client(store, monkeypatch, settings=settings) as client:
        root = f"/api/workspaces/{WORKSPACE_ID}/billing"
        assert (await client.get(root)).json()["checkout_mode"] == "disabled"
        assert (await client.post(root + "/checkout", json={"pack": "small"})).status_code == 503
        assert (await client.post("/api/billing/stripe/webhook", content=b"{}")).status_code == 503


async def test_workspace_member_can_read_the_wallet_but_cannot_buy_scores(store, project, monkeypatch):
    """Only workspace owners can start a Stripe Checkout session."""
    from personascore.ontology.backend.enums import MemberRole

    await store.memberships.add(WORKSPACE_ID, OTHER_USER.user_id, MemberRole.member)
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        root = f"/api/workspaces/{WORKSPACE_ID}/billing"
        assert (await client.get(root)).json()["owner"] is False
        assert (await client.post(root + "/checkout", json={"pack": "small"})).status_code == 403


async def test_research_on_a_persona_the_wizard_is_drafting_can_be_priced_before_it_exists(store, project, monkeypatch):
    """The wizard shows the price on its last step, before the persona it will research has been created."""
    request = UUID("6f1c2b8e-0d5e-4b7a-9f3e-2a1d4c5b6e7f")
    async with api_client(store, monkeypatch) as client:
        body = {"pricing_target": {"kind": "persona_research", "authoring_request_id": str(request)}}
        priced = await client.post(f"/api/projects/{PROJECT_ID}/billing/quote", json=body)
        assert priced.status_code == 200
        assert priced.json()["maximum_credits"] == "0"
        assert priced.json()["shortfall_credits"] == "0"
        missing = await client.post(
            f"/api/projects/{PROJECT_ID}/billing/quote",
            json={"pricing_target": {"kind": "persona_research", "persona_id": "per_x"}},
        )
        assert missing.status_code == 404, "an existing persona is still required without a request id"
    quote = await store.quotes.get(ProjectScope(workspace_id=WORKSPACE_ID, project_id=PROJECT_ID), priced.json()["id"])
    assert quote is not None
    assert quote.subject == draft_persona_id(ProjectScope(workspace_id=WORKSPACE_ID, project_id=PROJECT_ID), request)


async def test_standard_quotes_charge_one_credit_per_complete_card(store, project, monkeypatch):
    """The quote and the run price one result per card."""
    async with api_client(store, monkeypatch) as client:
        card = await client.post(
            f"/api/projects/{PROJECT_ID}/scorecards",
            json={
                "request_id": "req-1",
                "origin": "template",
                "name": "Plain pricing",
                "authoring_source": {"kind": "none"},
                "template": "first_impression",
            },
        )
        assert card.status_code == 201, card.text
        revision_id = card.json()["scorecard_revision_id"]
        body = {"pricing_target": {"kind": "score_run"}, "scorecard_revision_ids": [revision_id]}
        priced = await client.post(f"/api/projects/{PROJECT_ID}/billing/quote", json=body)
        assert priced.status_code == 200, priced.text
        assert priced.json()["standard_credits"] == priced.json()["maximum_credits"] == "1"
        assert priced.json()["premium_credits"] == "6"
        premium = await client.post(f"/api/projects/{PROJECT_ID}/billing/quote", json=body | {"judge_id": "premium"})
        assert premium.status_code == 200, premium.text
        assert premium.json()["maximum_credits"] == "6"
        run = {"scorecard_revision_ids": [revision_id], "quote_id": priced.json()["id"]}
        assert (await client.post(f"/api/projects/{PROJECT_ID}/score-runs", json=run)).status_code == 201
        missing = {"pricing_target": {"kind": "score_run"}, "scorecard_revision_ids": ["card_missing"]}
        assert (await client.post(f"/api/projects/{PROJECT_ID}/billing/quote", json=missing)).status_code == 409
