"""Workspace credit packs, project quotes, and Stripe's signed fulfillment endpoint."""

from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import stripe
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationError
from stripe.params.checkout import SessionCreateParams

from personascore.general.backend.billing.activity import Activity, activity
from personascore.general.backend.billing.catalog import PACKS, PREMIUM, STANDARD, Pack
from personascore.general.backend.billing.usage import offer
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.personas import draft_persona_id
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.purchases import Purchase
from personascore.general.backend.store.score_runs import MAX_RUN_CARDS
from personascore.general.backend.store.score_selection import ScoreSelectionError, select_scorecards
from personascore.general.backend.store.wallet import Tier
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.scope import OrgAccess, load_org, load_project
from personascore.ontology.backend.ids import OrgId, ScorecardId
from personascore.ontology.backend.scope import OrgScope

router = APIRouter(prefix="/api", tags=["billing"])


class WalletOut(BaseModel):
    """Balance, price book and a cursor-addressable page of history."""

    billing_mode: str = Field(default="prepaid", description="Workspace credit policy.")
    balance: float = Field(description="Currently available scores.")
    free_research: bool = Field(description="Whether one free research run remains.")
    owner: bool = Field(description="Whether the current user can purchase scores.")
    packs: list[Pack] = Field(description="Available score packs.")
    checkout_mode: Literal["disabled", "test", "live"] = Field(description="Stripe Checkout availability and mode.")
    history: list[Activity] = Field(description="Newest first: one row per job, and each grant or purchase.")
    confirmed: bool = Field(description="Whether the requested checkout return has been credited.")


@router.get("/orgs/{org_id}/billing")
async def wallet(
    access: OrgAccess = Depends(load_org),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
    purchase: str | None = None,
    before: int | None = None,
) -> WalletOut:
    """Read this organization's wallet or verify fulfillment after returning from Checkout."""
    latest = await store.wallet.open(access.scope)
    history = await activity(store, access.scope, before=before)
    payment = await store.wallet.get(access.scope, purchase) if purchase else None
    return WalletOut(
        billing_mode=settings.billing_mode,
        balance=float(latest.balance),
        free_research=latest.free_available,
        owner=access.membership.role == "owner",
        packs=PACKS if settings.billing_mode == "prepaid" else [],
        checkout_mode=settings.checkout_mode if settings.billing_mode == "prepaid" else "disabled",
        history=history,
        confirmed=bool(payment and payment.kind == "purchase"),
    )


class QuoteRequest(BaseModel):
    """Selected action and target; prices always come from the server."""

    action: Literal["score", "research"] = Field(description="Operation being priced.")
    subject: str | None = Field(default=None, max_length=2000, description="URL or persona id.")
    judge_id: str | None = Field(default=None, description="Saved workspace Judge. Omit for the default.")
    tier: Tier = Field(default="standard", description="Grading tier.")
    request_id: UUID | None = Field(
        default=None,
        description="For research on a persona the creation wizard has not created yet: the wizard's request id.",
    )
    scorecard_ids: list[ScorecardId] = Field(
        default_factory=list, max_length=MAX_RUN_CARDS, description="Current scorecard revisions to price for scoring."
    )


class QuoteOut(BaseModel):
    """The maximum and shortfall to display before submission."""

    id: str = Field(description="Single-use quote id.")
    maximum: float = Field(description="Maximum charge in scores.")
    billing_mode: str = Field(default="prepaid", description="Workspace credit policy.")
    model: str | None = Field(default=None, description="Grading model or panel pinned for this quote.")
    repeats: int | None = Field(default=None, description="Minimum requested samples per selected card.")
    standard_scores: int | None = Field(description="Standard total for these cards, or null for research.")
    premium_scores: int | None = Field(description="Premium total for these cards, or null for research.")
    shortfall: float = Field(description="Additional scores needed.")
    org_id: OrgId = Field(description="Workspace that owns the balance.")


@router.post("/projects/{project_id}/billing/quote")
async def quote(
    body: QuoteRequest,
    project: Project = Depends(load_project),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> QuoteOut:
    """Price the same URL and scorecards the ordinary scoring and research routes will use."""
    scope = project.scope
    ids = []
    subject = body.subject
    if body.action == "research":
        # A persona being drafted has no record yet; its id is fixed by the wizard's request (store/personas.py).
        if body.request_id is not None:
            subject = draft_persona_id(scope, body.request_id)
        elif not subject or not await store.personas.get(scope, subject):
            raise HTTPException(404, "That persona was not found.")
        # Research uses the same price regardless of which scoring tier the user last chose.
        if body.tier != "standard" or body.judge_id:
            raise HTTPException(422, "Research uses a fixed price.")
    else:
        subject = subject or project.product.url
        if not subject:
            raise HTTPException(409, "Give the address of the page to score.")
        try:
            ids = [card.id for card in await select_scorecards(store, scope, body.scorecard_ids)]
        except ScoreSelectionError as e:
            raise HTTPException(409, str(e)) from e
    # Quote the same validated revision set the worker will bind when reserving credits.
    result = await offer(
        store, settings, scope, body.action, subject, tier=body.tier, scorecard_ids=ids, judge_id=body.judge_id
    )
    balance = await store.wallet.open(scope.org)
    scale = int(settings.billing_mode == "prepaid")
    return QuoteOut(
        billing_mode=settings.billing_mode,
        model=result.model,
        repeats=result.repeats,
        standard_scores=len(ids) * scale * STANDARD if body.action == "score" else None,
        premium_scores=len(ids) * scale * settings.grade_repeats * PREMIUM if body.action == "score" else None,
        id=result.id,
        maximum=float(result.maximum),
        shortfall=float(max(0, result.maximum - balance.balance)),
        org_id=scope.org_id,
    )


class PackRequest(BaseModel):
    """Checkout selection; clients cannot set the monetary amount or scores."""

    pack: str = Field(description="Pack id in the current catalog.")
    request_id: UUID = Field(default_factory=uuid4, description="Client purchase attempt, reused when retrying checkout.")


class CheckoutOut(BaseModel):
    """Redirect destination created by Stripe."""

    url: str = Field(description="Hosted Stripe Checkout URL.")


@router.post("/orgs/{org_id}/billing/checkout")
async def checkout(
    body: PackRequest,
    access: OrgAccess = Depends(load_org),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> CheckoutOut:
    """Only owners may purchase credits for this workspace."""
    if access.membership.role != "owner":
        raise HTTPException(403, "Only a workspace owner can buy scores.")
    pack = next((p for p in PACKS if p.id == body.pack), None)
    if not pack:
        raise HTTPException(422, "Unknown score pack.")
    mode = settings.checkout_mode
    if mode == "disabled" or settings.billing_mode == "unmetered":
        raise HTTPException(503, "Score purchases are unavailable.")
    live = mode == "live"
    # Preserve the sandbox key for existing retries. An old client request must create a separate live intent.
    namespace = "personascore/live" if live else "personascore"
    attempt = uuid5(NAMESPACE_URL, f"{namespace}/{access.org.id}/{pack.id}/{body.request_id}").hex
    purchase = await store.purchases.create(
        access.scope,
        Purchase(id=f"buy_{attempt}", org_id=access.org.id, cents=pack.cents, scores=pack.scores, live=live),
    )
    root = f"{settings.billing_origin.rstrip('/')}/o/{access.org.id}/billing"
    client = stripe.StripeClient(settings.stripe_secret_key)
    scores_label = "scores" if live else "sandbox scores"
    params: SessionCreateParams = {
        "mode": "payment",
        "allowed_payment_method_types": ["card"],
        "client_reference_id": purchase.id,
        "metadata": {"org_id": access.org.id},
        "success_url": f"{root}?purchase={purchase.id}",
        "cancel_url": root,
        "line_items": [
            {
                "quantity": 1,
                "price_data": {
                    "currency": "usd",
                    "unit_amount": purchase.cents,
                    "product_data": {"name": f"{purchase.scores} Persona Score {scores_label}"},
                },
            }
        ],
    }
    if live:
        # Keep the advertised USD total even if Adaptive Pricing is enabled on the Stripe account.
        params["adaptive_pricing"] = {"enabled": False}
        params["metadata"] = {"org_id": access.org.id, "integration": "personascore"}
    try:
        session = await client.v1.checkout.sessions.create_async(params=params, options={"idempotency_key": purchase.id})
    except stripe.StripeError as exc:
        raise HTTPException(502, "Stripe checkout is unavailable. Try the purchase again.") from exc
    if session.livemode != live or not session.url:
        raise HTTPException(502, "Stripe did not return a checkout in the configured mode.")
    await store.purchases.bind(access.scope, purchase.id, session.id)
    return CheckoutOut(url=session.url)


class SessionMetadata(BaseModel):
    """Trusted only after raw-body signature verification."""

    org_id: OrgId = Field(description="Purchasing workspace from server-authored metadata.")


class PaidSession(BaseModel):
    """The signed session fields required to attribute a payment."""

    id: str = Field(description="Stripe session id.")
    mode: str = Field(description="Must be a one-time payment.")
    livemode: bool = Field(description="Whether the session belongs to the live Stripe account.")
    payment_status: str = Field(description="Only paid sessions may add scores.")
    currency: str = Field(description="Purchased currency.")
    amount_total: int = Field(description="Paid amount in cents.")
    client_reference_id: str = Field(description="Local purchase id.")
    metadata: SessionMetadata = Field(description="Workspace metadata.")


@router.post("/billing/stripe/webhook", status_code=204)
async def webhook(
    request: Request, settings: Settings = Depends(get_settings), store: Store = Depends(get_store)
) -> Response:
    """Fulfill a paid session exactly once even when Stripe redelivers the event."""
    mode = settings.checkout_mode
    if mode == "disabled":
        raise HTTPException(503, "Stripe Checkout is unconfigured.")
    live = mode == "live"
    try:
        event = stripe.Webhook.construct_event(
            await request.body(), request.headers.get("stripe-signature", ""), settings.stripe_webhook_secret
        )
        if event.livemode != live:
            raise HTTPException(400, "Stripe event mode does not match the configured mode.")
        if event.type != "checkout.session.completed":
            return Response(status_code=204)
        data = event.data.object.to_dict()
        metadata = data.get("metadata") or {}
        if live and metadata.get("integration") != "personascore":
            return Response(status_code=204)
        session = PaidSession.model_validate(data)
    except (ValueError, ValidationError, stripe.SignatureVerificationError) as e:
        raise HTTPException(400, "Invalid Stripe event.") from e
    if session.payment_status != "paid":
        return Response(status_code=204)
    scope = OrgScope(session.metadata.org_id)
    purchase = await store.purchases.get(scope, session.client_reference_id)
    if (
        not purchase
        or purchase.session != session.id
        or session.currency != "usd"
        or purchase.live != live
        or session.livemode != live
        or session.mode != "payment"
        or session.amount_total != purchase.cents
    ):
        raise HTTPException(409, "Payment does not match the recorded purchase.")
    await store.wallet.open(scope)
    await store.wallet.post(scope, purchase.id, "purchase", purchase.scores)
    return Response(status_code=204)
