"""Billing around real job entry points, delivered results, and interrupted or retried work."""

import pytest

from personascore.general.backend.billing.usage import check_reservation, offer, reserve, settle
from personascore.general.backend.config import Settings
from personascore.general.backend.store.jobs import JobPatch
from personascore.general.backend.store.store_testing import (
    SCOPE,
    candidate,
    evaluation,
    grading,
    job,
    persona,
    research,
    scorecard,
)
from personascore.general.backend.store.wallet import BillingConflictError
from personascore.ontology.backend.enums import JobKind, JobState
from personascore.personas.backend.research import start_research
from personascore.scorecards.backend.runs import start_run

pytestmark = [pytest.mark.component, pytest.mark.record_store]
SETTINGS = Settings()


@pytest.mark.parametrize(("tier", "cost", "effort"), [("standard", 1, "medium"), ("premium", 3, "high")])
async def test_only_saved_grades_up_to_the_quoted_count_are_charged(store, project, tier, cost, effort):
    """Settings and price survive retries, including a missing grade and an automatic extra sample."""
    await store.wallet.open(SCOPE.workspace)
    await store.wallet.post(SCOPE.workspace, "purchase-test", "purchase", 20)
    for key in ("a", "b"):
        await store.scorecards.insert(SCOPE, scorecard(f"card_{key}", scorecard_id=f"scl_{key}"))
    run, started = await start_run(
        store, SETTINGS, project, "user", None, tier=tier, scorecard_revision_ids=["card_a", "card_b"]
    )
    assert run.effort == effort
    assert (await store.wallet.open(SCOPE.workspace)).balance == 28 - (2 if tier == "standard" else 4 * cost)
    for i, (key, totals) in enumerate([("card_a", [50, 50, 50]), ("card_b", [50])]):
        await store.scorecard_evaluations.insert(
            SCOPE, evaluation(f"eval_{i}", run_id=run.id, scorecard_revision_id=key, sample_scores=totals)
        )
    await store.jobs.update(SCOPE, started.id, JobPatch(state=JobState.done))
    for _ in range(2):
        await settle(store, SCOPE, started.id)
    assert (await store.wallet.open(SCOPE.workspace)).balance == 28 - (0 if tier == "standard" else 3 * cost)


async def test_free_research_is_restored_after_failure_and_consumed_on_delivery(store, project):
    """A failed trial may be retried, and a successful one never charges the eight starter scores."""
    person = await store.personas.insert(SCOPE, persona())
    terms = await offer(store, SETTINGS, SCOPE, "research", person.id)
    failed = await start_research(store, SETTINGS, person, "user", quote_id=terms.id)
    assert failed.id != terms.id
    assert failed.quote_id == terms.id
    await store.jobs.update(SCOPE, failed.id, JobPatch(state=JobState.failed))
    await settle(store, SCOPE, failed.id)
    assert (await store.wallet.open(SCOPE.workspace)).free_available
    successful = await start_research(store, SETTINGS, person, "user")
    await store.research.insert(SCOPE, research(job_id=successful.id))
    await store.jobs.update(SCOPE, successful.id, JobPatch(state=JobState.done))
    await settle(store, SCOPE, successful.id)
    wallet = await store.wallet.open(SCOPE.workspace)
    assert (wallet.balance, wallet.free_available) == (8, False)
    with pytest.raises(BillingConflictError, match="92 more credits"):
        await start_research(store, SETTINGS, person, "user")


async def test_changed_card_selection_cannot_redeem_a_prior_quote(store, project):
    """Adding a card cannot quietly raise the accepted charge."""
    await store.scorecards.insert(SCOPE, scorecard("card_a", scorecard_id="scl_a"))
    terms = await offer(store, SETTINGS, SCOPE, "score", project.product.url, scorecard_revision_ids=["card_a"])
    await store.scorecards.insert(SCOPE, scorecard("card_b", scorecard_id="scl_b"))
    with pytest.raises(BillingConflictError, match="Refresh"):
        await start_run(
            store, SETTINGS, project, "user", None, quote_id=terms.id, scorecard_revision_ids=["card_a", "card_b"]
        )
    assert (await store.wallet.open(SCOPE.workspace)).balance == 8


async def test_orphaned_hold_is_recoverable_and_cannot_be_redeemed_again(store, project):
    """A process may die between reservation and job insertion."""
    quote = await reserve(store, SETTINGS, SCOPE, "research", "per_a", tier="standard", quote_id=None)
    await settle(store, SCOPE, quote.job_id)
    with pytest.raises(BillingConflictError, match="already been used"):
        await reserve(store, SETTINGS, SCOPE, "research", "per_a", tier="standard", quote_id=quote.id)
    assert (await store.wallet.open(SCOPE.workspace)).free_available


async def test_expired_quote_cannot_reserve_a_balance(store, project):
    """Changing the clock beyond quote expiry requires fresh consent."""
    from datetime import timedelta

    from personascore.ontology.backend.stored import now

    terms = await offer(store, SETTINGS, SCOPE, "research", "per_a")
    await store.quotes.delete(SCOPE, terms.id)
    await store.quotes.insert(SCOPE, terms.model_copy(update={"expires": now() - timedelta(seconds=1)}))
    with pytest.raises(BillingConflictError, match="Refresh"):
        await reserve(store, SETTINGS, SCOPE, "research", "per_a", tier="standard", quote_id=terms.id)
    assert (await store.wallet.open(SCOPE.workspace)).free_available


async def test_sweep_releases_an_expired_jobs_hold(store, project, monkeypatch):
    """A lost worker cannot leave scores permanently reserved."""
    from datetime import timedelta

    from personascore.general.backend.work import jobs

    await store.scorecards.insert(SCOPE, scorecard("card_a"))
    batched = Settings(grading_batch_min_cards=1)
    run, job = await start_run(store, batched, project, "user", None, scorecard_revision_ids=["card_a"])
    assert job.batch_deadline is not None
    later = job.batch_deadline + timedelta(minutes=1)
    monkeypatch.setattr(jobs, "now", lambda: later)
    await jobs.expire_lost_jobs(store, SCOPE)
    assert (await store.wallet.open(SCOPE.workspace)).balance == 8
    expired = await store.jobs.get(SCOPE, run.job_id)
    assert expired is not None and expired.state == "failed"


async def test_a_usable_quote_passes_the_check_without_moving_any_balance(store, project):
    """The wizard checks before it creates the persona, and only the later reservation spends."""
    terms = await offer(store, SETTINGS, SCOPE, "research", "per_draft")
    await check_reservation(store, SCOPE, "research", "per_draft", quote_id=terms.id)
    wallet = await store.wallet.open(SCOPE.workspace)
    assert (wallet.balance, wallet.free_available) == (8, True)
    assert await reserve(store, SETTINGS, SCOPE, "research", "per_draft", tier="standard", quote_id=terms.id)


async def test_the_check_refuses_what_the_reservation_would_refuse(store, project):
    other = await offer(store, SETTINGS, SCOPE, "research", "per_other")
    with pytest.raises(BillingConflictError, match="Refresh"):
        await check_reservation(store, SCOPE, "research", "per_draft", quote_id=other.id)
    with pytest.raises(BillingConflictError, match="Price"):
        await check_reservation(store, SCOPE, "research", "per_draft", quote_id=None)
    await store.wallet.post(SCOPE.workspace, "spend-free", "reserve", 0, free_change=-1)
    paid = await offer(store, SETTINGS, SCOPE, "research", "per_draft")
    with pytest.raises(BillingConflictError, match="more credits"):
        await check_reservation(store, SCOPE, "research", "per_draft", quote_id=paid.id)


async def test_an_optimization_holds_its_planned_gradings_and_is_charged_for_those_delivered(store, project):
    """The quote is the most it can cost; what was not graded, in a run that failed or fell short, comes back."""
    await store.wallet.open(SCOPE.workspace)
    await store.wallet.post(SCOPE.workspace, "purchase-test", "purchase", 20)
    terms = await offer(store, SETTINGS, SCOPE, "optimize", "quick:card_1", scorecard_revision_ids=["card_1"], gradings=12)
    assert (terms.maximum, terms.unit, terms.gradings) == (12, 1, 12)
    held = await reserve(
        store,
        SETTINGS,
        SCOPE,
        "optimize",
        "quick:card_1",
        tier="standard",
        quote_id=terms.id,
        scorecard_revision_ids=["card_1"],
        gradings=12,
    )
    assert (await store.wallet.open(SCOPE.workspace)).balance == 28 - 12
    await store.jobs.insert(SCOPE, job(held.job_id, kind=JobKind.content_optimization, target_id="opt_1", state="failed"))
    await store.candidates.insert(SCOPE, candidate("cand_1", gradings=[grading(), grading(60, check=2)]))
    await store.candidates.insert(SCOPE, candidate("cand_2", gradings=[grading(70)]))
    for _ in range(2):
        await settle(store, SCOPE, held.job_id)
    assert (await store.wallet.open(SCOPE.workspace)).balance == 28 - 3


async def test_an_optimization_quote_cannot_be_redeemed_for_more_work_than_it_priced(store, project):
    terms = await offer(store, SETTINGS, SCOPE, "optimize", "quick:card_1", scorecard_revision_ids=["card_1"], gradings=8)
    with pytest.raises(BillingConflictError, match="Refresh"):
        await reserve(
            store,
            SETTINGS,
            SCOPE,
            "optimize",
            "quick:card_1",
            tier="standard",
            quote_id=terms.id,
            scorecard_revision_ids=["card_1"],
            gradings=9,
        )
    assert (await store.wallet.open(SCOPE.workspace)).balance == 8


async def test_standard_score_reserves_one_credit_per_card_and_charges_only_complete_nines(store, project):
    """Nine direct samples produce one billable result; incomplete panels refund the hold."""
    from personascore.general.backend.billing.catalog import PACKS

    assert [(p.credits, p.cents) for p in PACKS] == [(100, 500), (500, 2500), (2000, 10000)]
    for key in ("a", "b"):
        await store.scorecards.insert(SCOPE, scorecard(f"card_{key}", scorecard_id=f"scl_{key}"))
    run, started = await start_run(store, SETTINGS, project, "user", None, scorecard_revision_ids=["card_a", "card_b"])
    assert (await store.wallet.open(SCOPE.workspace)).balance == 6
    for key, count in [("a", 9), ("b", 8)]:
        await store.scorecard_evaluations.insert(
            SCOPE, evaluation(f"eval_{key}", run_id=run.id, scorecard_revision_id=f"card_{key}", sample_scores=[50] * count)
        )
    await store.jobs.update(SCOPE, started.id, JobPatch(state=JobState.done))
    await settle(store, SCOPE, started.id)
    assert (await store.wallet.open(SCOPE.workspace)).balance == 7


async def test_standard_run_pins_grouping_from_its_quote(store, project):
    card = await store.scorecards.insert(SCOPE, scorecard())
    original = Settings(grading_criteria_per_call=2)
    quote = await offer(store, original, SCOPE, "score", project.product.url, scorecard_revision_ids=[card.id])
    run, _ = await start_run(
        store,
        Settings(grading_criteria_per_call=1),
        project,
        "user",
        None,
        quote_id=quote.id,
        scorecard_revision_ids=[card.id],
    )
    assert run.grading_criteria_per_call == 2
    assert run.judge == quote.judge
    assert run.judge is not None and sum(entry.repeats for entry in run.judge.models) == 9


async def test_custom_quote_prices_and_settles_only_complete_cards(store, project):
    from personascore.general.backend.llm.judges import JudgeConfiguration, JudgeModel

    config = JudgeConfiguration(models=(JudgeModel(model="gpt-6-luna", repeats=1, effort="medium"),), criteria_per_call=2)
    judge = await store.judges.create(SCOPE.workspace, "Quick", config)
    card = await store.scorecards.insert(SCOPE, scorecard())
    quoted = await offer(
        store, SETTINGS, SCOPE, "score", project.product.url, judge_id=judge.id, scorecard_revision_ids=[card.id]
    )
    assert 0 < quoted.unit < 1
    run, started = await start_run(
        store, SETTINGS, project, "user", None, judge_id=judge.id, quote_id=quoted.id, scorecard_revision_ids=[card.id]
    )
    assert run.judge == config
    await store.scorecard_evaluations.insert(
        SCOPE, evaluation("eval_paid", run_id=run.id, scorecard_revision_id=card.id, sample_scores=[60])
    )
    await store.jobs.update(SCOPE, started.id, JobPatch(state=JobState.done))
    await settle(store, SCOPE, started.id)
    assert (await store.wallet.open(SCOPE.workspace)).balance == 8 - quoted.unit


async def test_archive_or_price_refresh_does_not_change_an_issued_quote(store, project):
    from personascore.general.backend.billing.judge_prices import repository_book
    from personascore.general.backend.llm.judges import JudgeConfiguration, JudgeModel
    from personascore.ontology.backend.stored import now

    profile = JudgeConfiguration(models=(JudgeModel(model="gpt-6-luna", effort="low", repeats=2),), criteria_per_call=2)
    saved = await store.judges.create(SCOPE.workspace, "Review", profile)
    card = await store.scorecards.insert(SCOPE, scorecard())
    ids = [card.id]
    quote = await offer(store, SETTINGS, SCOPE, "score", project.product.url, scorecard_revision_ids=ids, judge_id=saved.id)
    await store.judges.revise(SCOPE.workspace, saved.id, 1, "Retired", profile, archived=True)
    await store.judges.publish(now(), repository_book())
    with pytest.raises(BillingConflictError, match="available"):
        await offer(store, SETTINGS, SCOPE, "score", project.product.url, scorecard_revision_ids=ids, judge_id=saved.id)
    with pytest.raises(BillingConflictError, match="Judge on the quote"):
        await start_run(store, SETTINGS, project, "user", None, scorecard_revision_ids=ids, quote_id=quote.id)
    run, job = await start_run(
        store, SETTINGS, project, "user", None, scorecard_revision_ids=ids, quote_id=quote.id, judge_id=saved.id
    )
    assert run.judge_name == "Review" and run.judge_revision == 1 and run.judge == profile
    await store.scorecard_evaluations.insert(
        SCOPE, evaluation(run_id=run.id, scorecard_revision_id=card.id, sample_scores=[60])
    )
    await store.jobs.update(SCOPE, job.id, JobPatch(state=JobState.done))
    await settle(store, SCOPE, job.id)
    assert (await store.wallet.open(SCOPE.workspace)).balance == 8


@pytest.mark.parametrize(("action", "tier"), [("score", "premium"), ("research", "standard")])
async def test_standard_judge_cannot_be_substituted_for_other_quote_terms(store, action, tier):
    with pytest.raises(BillingConflictError, match="Judge"):
        await offer(store, SETTINGS, SCOPE, action, "subject", tier=tier, judge_id="standard")
    terms = await offer(store, SETTINGS, SCOPE, action, "subject", tier=tier)
    with pytest.raises(BillingConflictError, match="Judge"):
        await reserve(store, SETTINGS, SCOPE, action, "subject", tier=tier, judge_id="standard", quote_id=terms.id)


async def test_self_hosted_standard_quote_pins_one_judge_and_needs_no_credits(store, project):
    settings = Settings.model_validate(
        {"deployment_preset": "local", "model_analysis": "openai:my-judge", "openai_api_key": "offline"}
    )
    terms = await offer(store, settings, SCOPE, "score", project.product.url, scorecard_revision_ids=["card_a"])
    assert (terms.model, terms.repeats, terms.maximum) == ("openai:my-judge", settings.grade_repeats, 0)
    terms = await reserve(
        store,
        settings,
        SCOPE,
        "score",
        project.product.url,
        tier="standard",
        quote_id=terms.id,
        scorecard_revision_ids=["card_a"],
    )
    assert terms.judge and [entry.model for entry in terms.judge.models] == ["openai:my-judge"]
    assert terms.unit == 0
    with pytest.raises(BillingConflictError, match="already been used"):
        await reserve(
            store,
            settings,
            SCOPE,
            "score",
            project.product.url,
            tier="standard",
            quote_id=terms.id,
            scorecard_revision_ids=["card_a"],
        )
    assert (await store.wallet.open(SCOPE.workspace)).balance == 8
