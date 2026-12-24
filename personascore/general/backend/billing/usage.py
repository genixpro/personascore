"""Price user-visible work before enqueue and settle against durable results, independently of vendor costs."""

from datetime import timedelta
from decimal import Decimal
from typing import Literal

from personascore.general.backend.billing.catalog import PREMIUM, RESEARCH, STANDARD, VERSION
from personascore.general.backend.billing.judge_refresh import custom_price, published_prices
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.features import feature_issues, missing_setting
from personascore.general.backend.llm.judges import JudgeConfiguration
from personascore.general.backend.store import Store
from personascore.general.backend.store.wallet import BillingConflictError, Quote, Tier
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import now

Action = Literal["score", "research", "improve"]
"""What a quote prices: a page's score, a persona's research, or an AI improvement's gradings."""


def _require_provider(settings: Settings, action: Action, model: str, judge: JudgeConfiguration | None) -> None:
    """Check the actual model pinned to the work before reserving a balance."""
    if settings.deployment_preset not in ("local", "self-hosted"):
        return
    if judge:
        for entry in judge.models:
            _require_provider(settings, action, entry.model, None)
        return
    features = feature_issues(settings, grade=model)
    issue = (
        missing_setting(settings, model)
        if action == "improve"
        else features["research" if action == "research" else "scoring"]
    )
    if issue:
        raise BillingConflictError(f"Configure {issue} before starting this work.")


async def offer(
    store: Store,
    settings: Settings,
    scope: ProjectScope,
    action: Action,
    subject: str,
    *,
    tier: Tier = "standard",
    scorecard_revision_ids: list[str] | None = None,
    judge_id: str | None = None,
    gradings: int = 0,
) -> Quote:
    """Snapshot the maximum cost and grader, and reserve an ID for the eventual job.

    A standard credit buys one complete nine-grade card. Premium quotes retain their per-repeat price.
    An AI improvement is priced per grading it may make (`gradings`): every
    version graded by every judge, which the AI writer counts (improvements/backend/writing.py).
    """
    if judge_id is not None and (action != "score" or tier != "standard"):
        raise BillingConflictError("Choose a Judge for standard scorecard grading.")
    wallet = await store.wallet.open(scope.workspace)
    free = settings.billing_mode == "prepaid" and action == "research" and wallet.free_available
    unit = (0 if free else RESEARCH) if action == "research" else (PREMIUM if tier == "premium" else STANDARD)
    ids = sorted(scorecard_revision_ids or [])
    standard = action == "score" and tier == "standard"
    judge = JudgeConfiguration.standard(settings) if standard else None
    # Premium keeps per-sample billing while using the same pinned Judge format.
    if action == "score" and tier == "premium":
        judge = JudgeConfiguration.premium(settings)
    saved = None
    version = None
    unit = Decimal(unit)
    if judge_id and judge_id != "standard":
        if not standard or judge is None:
            raise BillingConflictError("Choose a Judge for standard scorecard grading.")
        saved = await store.judges.get(scope.workspace, judge_id)
        if saved is None or saved.archived:
            raise BillingConflictError("Choose an available workspace Judge.")
        version, book = await published_prices(store)
        try:
            unit = Decimal(custom_price(book, saved.config, settings)) / 1000
        except ValueError as exc:
            raise BillingConflictError(str(exc)) from exc
        judge = saved.config
    model = settings.standard_model if standard else settings.model_analysis
    model = (settings.premium_model or model) if tier == "premium" else model
    if action == "research":
        model = settings.research_model
    _require_provider(settings, action, model, judge)
    if settings.billing_mode == "unmetered":
        unit = Decimal(0)
    if action == "research":
        maximum = unit
    elif action == "improve":
        maximum = unit * gradings
    elif standard:
        maximum = unit * len(ids)
    else:
        maximum = unit * len(ids) * settings.grade_repeats
    quote = Quote(
        id=new_id("quote"),
        job_id=new_id("job"),
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        subject=subject,
        tier=tier,
        action=action,
        scorecard_revision_ids=ids,
        catalog=VERSION,
        unit=Decimal(unit),
        free=free,
        repeats=sum(entry.repeats for entry in judge.models) if judge else settings.grade_repeats,
        gradings=gradings,
        judge=judge,
        judge_id=saved.id if saved else None,
        judge_name=saved.name if saved else tier.capitalize() if action == "score" else None,
        judge_revision=saved.revision if saved else None,
        price_version=version,
        model=judge.models[0].model if judge else model,
        effort=settings.premium_effort if tier == "premium" else settings.effort_analysis,
        maximum=Decimal(maximum),
        expires=now() + timedelta(minutes=10),
    )
    return await store.quotes.insert(scope, quote)


async def reserve(
    store: Store,
    settings: Settings,
    scope: ProjectScope,
    action: Action,
    subject: str,
    *,
    tier: Tier,
    quote_id: str | None,
    scorecard_revision_ids: list[str] | None = None,
    judge_id: str | None = None,
    gradings: int = 0,
) -> Quote:
    """Reserve the quoted maximum, or price and reserve it now for a caller that sent no quote.

    Callers without a quote receive the same pricing and balance checks as the quote-first UI.
    """
    quote = (
        await store.quotes.get(scope, quote_id)
        if quote_id
        else await offer(
            store,
            settings,
            scope,
            action,
            subject,
            tier=tier,
            scorecard_revision_ids=scorecard_revision_ids,
            gradings=gradings,
            judge_id=judge_id,
        )
    )
    quote = _require_terms(quote, action, subject, tier, scorecard_revision_ids, gradings=gradings)
    if (judge_id is not None and (quote.judge is None or tier != "standard")) or quote.judge_id != (
        None if judge_id == "standard" else judge_id
    ):
        raise BillingConflictError("Choose the Judge on the quote.")

    _require_provider(settings, action, quote.model, quote.judge)
    await store.wallet.post(
        scope.workspace, quote.job_id, "reserve", -quote.maximum, project_id=scope.project_id, free_change=-int(quote.free)
    )
    return quote


def _require_terms(
    quote: Quote | None,
    action: str,
    subject: str,
    tier: Tier,
    scorecard_revision_ids: list[str] | None,
    *,
    gradings: int = 0,
) -> Quote:
    """The quote, once it is known to be current and to price exactly this work; BillingConflictError otherwise."""
    if (
        not quote
        or quote.expires <= now()
        or quote.subject != subject
        or quote.action != action
        or quote.tier != tier
        or quote.scorecard_revision_ids != sorted(scorecard_revision_ids or [])
        or quote.gradings != gradings
        or quote.catalog != VERSION
    ):
        raise BillingConflictError("The work or its price changed. Refresh the quote.")
    return quote


async def check_reservation(
    store: Store,
    scope: ProjectScope,
    action: Action,
    subject: str,
    *,
    quote_id: str | None,
    tier: Tier = "standard",
) -> None:
    """Raise BillingConflictError if `reserve` would refuse this quote now; move no balance and write nothing.

    For work whose records are written before it is reserved, such as a persona the wizard creates and then
    researches, so a refusal leaves nothing behind. A reservation can still lose a race afterwards; the caller
    keeps what it wrote and reports the work as not started.
    """
    # Unlike `reserve`, no quote is made here on the caller's behalf: making one writes, and the user must see the
    # price before work whose records come first.
    if not quote_id:
        raise BillingConflictError("Price the work before starting it.")
    found = await store.quotes.get(scope, quote_id)
    quote = _require_terms(found, action, subject, tier, None, gradings=found.gradings if found else 0)
    if await store.wallet.get(scope.workspace, quote.job_id):
        raise BillingConflictError("This quote has already been used.")
    # The same balance and allowance checks the wallet makes when `reserve` posts the hold.
    wallet = await store.wallet.open(scope.workspace)
    if quote.free and not wallet.free_available:
        raise BillingConflictError("The free research allowance changed. Refresh the quote.")
    if wallet.balance < quote.maximum:
        raise BillingConflictError(f"This workspace needs {quote.maximum - wallet.balance} more credits.")


async def settle(store: Store, scope: ProjectScope, job_id: str) -> None:
    """Release unused credits, including free research when no packet was delivered. Safe to replay."""
    quotes = await store.quotes.for_jobs(scope, [job_id])
    if not quotes or not await store.wallet.get(scope.workspace, job_id):
        return
    quote = quotes[0]
    # The reservation can outlive an interrupted submission, even if its job was never inserted.
    job = await store.jobs.get(scope, job_id)
    if job and job.active:
        return
    delivered = 0
    if quote.action == "research":
        delivered = int(await store.research.produced_by(scope, job_id))
    elif quote.action == "improve":
        # Every grading a version holds was a usable answer from one judge: that is what was delivered.
        delivered = await store.improvement_versions.gradings_delivered(scope, job.target_id) if job else 0
    elif job:
        evaluations = await store.scorecard_evaluations.for_run(scope, job.target_id)
        if quote.tier == "standard":
            delivered = sum(e.score is not None and len(e.sample_scores) == quote.repeats for e in evaluations)
        else:
            # Older reservations and premium scores keep the per-repeat terms they accepted.
            delivered = sum(min(len(e.sample_scores), quote.repeats) for e in evaluations)
    charged = min(quote.maximum, delivered * quote.unit)
    await store.wallet.post(
        scope.workspace,
        f"settle:{job_id}",
        "settle",
        quote.maximum - charged,
        free_change=int(quote.free and not delivered),
        charged=charged,
        project_id=scope.project_id,
    )
    await store.wallet.close_hold(scope, job_id)
