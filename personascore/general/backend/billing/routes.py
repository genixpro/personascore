"""Workspace credit packs, project quotes, and Stripe's signed fulfillment endpoint."""

from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import stripe
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from stripe.params.checkout import SessionCreateParams

from personascore.general.backend.billing.activity import Activity, activity
from personascore.general.backend.billing.catalog import PACKS, PREMIUM, STANDARD, CreditPack
from personascore.general.backend.billing.usage import offer
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.personas import draft_persona_id
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.purchases import Purchase
from personascore.general.backend.store.score_runs import MAX_RUN_CARDS
from personascore.general.backend.store.score_selection import ScoreSelectionError, select_scorecards
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.scope import WorkspaceAccess, load_project, load_workspace
from personascore.ontology.backend.credits import CreditText
from personascore.ontology.backend.ids import ScorecardRevisionId, WorkspaceId
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.ontology.backend.scoring_input import DocumentScoringInput, ScoringInput, WebScoringInput

router = APIRouter(prefix="/api", tags=["billing"])


class WalletOut(BaseModel):
    """Balance, price book and a cursor-addressable page of history."""

    billing_mode: str = Field(default="prepaid", description="Workspace credit policy.")
    balance_credits: CreditText = Field(description="Currently available credits.")
    free_research: bool = Field(description="Whether one free research run remains.")
    owner: bool = Field(description="Whether the current user can purchase credits.")
    packs: list[CreditPack] = Field(description="Available credit packs.")
    checkout_mode: Literal["disabled", "test", "live"] = Field(description="Stripe Checkout availability and mode.")
    history: list[Activity] = Field(description="Newest first: one row per job, and each grant or purchase.")
    confirmed: bool = Field(description="Whether the requested checkout return has been credited.")


@router.get("/workspaces/{workspace_id}/billing")
async def wallet(
    access: WorkspaceAccess = Depends(load_workspace),
    store: Store = Depends(get_store),
    settings: Settings = Depends(get_settings),
    purchase: str | None = None,
    before: int | None = None,
) -> WalletOut:
    """Read this workspace's wallet or verify fulfillment after returning from Checkout."""
    latest = await store.wallet.open(access.scope)
    history = await activity(store, access.scope, before=before)
    payment = await store.wallet.get(access.scope, purchase) if purchase else None
    return WalletOut(
        billing_mode=settings.billing_mode,
        balance_credits=latest.balance,
        free_research=latest.free_available,
        owner=access.membership.role == "owner",
        packs=PACKS if settings.billing_mode == "prepaid" else [],
        checkout_mode=settings.checkout_mode if settings.billing_mode == "prepaid" else "disabled",
        history=history,
        confirmed=bool(payment and payment.kind == "purchase"),
    )


class ScoreRunPricingTarget(BaseModel):
    """The input that will be evaluated in a score run."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["score_run"] = Field(description="Score run pricing target.")
    scoring_input: ScoringInput = Field(default_factory=WebScoringInput, description="Web page or document to score.")


class PersonaResearchPricingTarget(BaseModel):
    """An existing persona, or the authoring request for a persona being created."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["persona_research"] = Field(description="Persona research pricing target.")
    persona_id: str | None = Field(default=None, description="Existing persona to research.")
    authoring_request_id: UUID | None = Field(default=None, description="Authoring request for a new persona.")

    @model_validator(mode="after")
    def select_persona(self) -> Self:
        """Require a saved persona or the authoring request that will create it."""
        if (self.persona_id is None) == (self.authoring_request_id is None):
            raise ValueError("Choose either a persona or its authoring request.")
        return self


PricingTarget = Annotated[ScoreRunPricingTarget | PersonaResearchPricingTarget, Field(discriminator="kind")]


class QuoteRequest(BaseModel):
    """Selected pricing target and scoring options. Prices always come from the server."""

    model_config = ConfigDict(extra="forbid")
    pricing_target: PricingTarget = Field(description="The work these credit terms will price.")
    judge_id: str | None = Field(default=None, description="Saved workspace Judge. Omit for the default.")
    scorecard_revision_ids: list[ScorecardRevisionId] = Field(
        default_factory=list, max_length=MAX_RUN_CARDS, description="Current scorecard revisions to price for scoring."
    )


class QuoteOut(BaseModel):
    """The maximum and shortfall to display before submission."""

    id: str = Field(description="Single-use quote id.")
    maximum_credits: CreditText = Field(description="Maximum charge in credits.")
    billing_mode: str = Field(default="prepaid", description="Workspace credit policy.")
    model: str | None = Field(default=None, description="Grading model or panel pinned for this quote.")
    repeats: int | None = Field(default=None, description="Minimum requested samples per selected card.")
    standard_credits: CreditText | None = Field(description="Standard total for these cards, or null for research.")
    premium_credits: CreditText | None = Field(description="Premium total for these cards, or null for research.")
    shortfall_credits: CreditText = Field(description="Additional credits needed.")
    workspace_id: WorkspaceId = Field(description="Workspace that owns the balance.")


@router.post("/projects/{project_id}/billing/quote")
async def quote(
    body: QuoteRequest,
    project: Project = Depends(load_project),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> QuoteOut:
    """Price the same URL and scorecards the ordinary scoring and research routes will use."""
    scope = project.scope
    ids: list[str] = []
    target = body.pricing_target
    if isinstance(target, PersonaResearchPricingTarget):
        action: Literal["score", "research"] = "research"
        if target.authoring_request_id is not None:
            subject = draft_persona_id(scope, target.authoring_request_id)
        elif target.persona_id and await store.personas.get(scope, target.persona_id):
            subject = target.persona_id
        else:
            raise HTTPException(404, "That persona was not found.")
        # Research is priced independently of scoring configuration.
        if body.judge_id or body.scorecard_revision_ids:
            raise HTTPException(422, "Research uses a fixed price and no scorecards.")
    else:
        action = "score"
        scoring_input = target.scoring_input
        subject = scoring_input.document_id if isinstance(scoring_input, DocumentScoringInput) else scoring_input.url
        subject = subject or project.product.url
        if not subject:
            raise HTTPException(409, "Give the address of the page to score.")
        # Quotes bind the same scoped selection the submission will validate.
        try:
            ids = [card.id for card in await select_scorecards(store, scope, body.scorecard_revision_ids)]
        except ScoreSelectionError as e:
            raise HTTPException(409, str(e)) from e
    result = await offer(
        store,
        settings,
        scope,
        action,
        subject,
        tier="premium" if body.judge_id == "premium" else "standard",
        scorecard_revision_ids=ids,
        judge_id=None if body.judge_id == "premium" else body.judge_id,
    )
    balance = await store.wallet.open(scope.workspace)
    scale = int(settings.billing_mode == "prepaid")
    return QuoteOut(
        billing_mode=settings.billing_mode,
        model=result.model,
        repeats=result.repeats,
        standard_credits=Decimal(len(ids) * scale * STANDARD) if action == "score" else None,
        premium_credits=Decimal(len(ids) * scale * settings.grade_repeats * PREMIUM) if action == "score" else None,
        id=result.id,
        maximum_credits=result.maximum,
        shortfall_credits=max(Decimal(0), result.maximum - balance.balance),
        workspace_id=scope.workspace_id,
    )


class PackRequest(BaseModel):
    """Checkout selection; clients cannot set the monetary amount or credits."""

    pack: str = Field(description="Pack id in the current catalog.")
    request_id: UUID = Field(default_factory=uuid4, description="Client purchase attempt, reused when retrying checkout.")


class CheckoutOut(BaseModel):
    """Redirect destination created by Stripe."""

    url: str = Field(description="Hosted Stripe Checkout URL.")


@router.post("/workspaces/{workspace_id}/billing/checkout")
async def checkout(
    body: PackRequest,
    access: WorkspaceAccess = Depends(load_workspace),
    settings: Settings = Depends(get_settings),
    store: Store = Depends(get_store),
) -> CheckoutOut:
    """Only owners may purchase credits for this workspace."""
    if access.membership.role != "owner":
        raise HTTPException(403, "Only a workspace owner can buy credits.")
    pack = next((p for p in PACKS if p.id == body.pack), None)
    if not pack:
        raise HTTPException(422, "Unknown credit pack.")
    mode = settings.checkout_mode
    if mode == "disabled" or settings.billing_mode == "unmetered":
        raise HTTPException(503, "Credit purchases are unavailable.")
    live = mode == "live"
    # Preserve the sandbox key for existing retries. An old client request must create a separate live intent.
    namespace = "personascore/live" if live else "personascore"
    attempt = uuid5(NAMESPACE_URL, f"{namespace}/{access.workspace.id}/{pack.id}/{body.request_id}").hex
    purchase = await store.purchases.create(
        access.scope,
        Purchase(
            id=f"buy_{attempt}", workspace_id=access.workspace.id, cents=pack.cents, credits=int(pack.credits), live=live
        ),
    )
    root = f"{settings.resolved_checkout_return_origin}/w/{access.workspace.id}/billing"
    client = stripe.StripeClient(settings.stripe_secret_key)
    credits_label = "credits" if live else "sandbox credits"
    params: SessionCreateParams = {
        "mode": "payment",
        "allowed_payment_method_types": ["card"],
        "client_reference_id": purchase.id,
        "metadata": {"workspace_id": access.workspace.id},
        "success_url": f"{root}?purchase={purchase.id}",
        "cancel_url": root,
        "line_items": [
            {
                "quantity": 1,
                "price_data": {
                    "currency": "usd",
                    "unit_amount": purchase.cents,
                    "product_data": {"name": f"{purchase.credits} Persona Score {credits_label}"},
                },
            }
        ],
    }
    if live:
        # Keep the advertised USD total even if Adaptive Pricing is enabled on the Stripe account.
        params["adaptive_pricing"] = {"enabled": False}
        params["metadata"] = {"workspace_id": access.workspace.id, "integration": "personascore"}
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

    workspace_id: WorkspaceId = Field(description="Purchasing workspace from server-authored metadata.")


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
        # A signed Stripe event still needs to belong to the configured account mode.
        if event.livemode != live:
            raise HTTPException(400, "Stripe event mode does not match the configured mode.")
        if event.type != "checkout.session.completed":
            return Response(status_code=204)
        # Live metadata identifies which integration initiated the payment.
        data = event.data.object.to_dict()
        metadata = data.get("metadata") or {}
        if live and metadata.get("integration") != "personascore":
            return Response(status_code=204)
        session = PaidSession.model_validate(data)
    except (ValueError, ValidationError, stripe.SignatureVerificationError) as e:
        raise HTTPException(400, "Invalid Stripe event.") from e
    if session.payment_status != "paid":
        return Response(status_code=204)
    scope = WorkspaceScope(session.metadata.workspace_id)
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
    await store.wallet.post(scope, purchase.id, "purchase", purchase.credits)
    return Response(status_code=204)
