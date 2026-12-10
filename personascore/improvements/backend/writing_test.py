"""Improvements: when one may start and what it holds, then what the job writes, judges, checks and charges.

The model is a double that writes the versions each test lists and scores them from a table, so nothing here
reaches a model. The format is the sample hero; the scorecard is the sample card.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from personascore.conftest import PROJECT_ID, USER_ID, WORKSPACE_ID
from personascore.general.backend import work
from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.formats import ContentFormatDefinition
from personascore.general.backend.store.jobs import JobPatch
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, ai_improvement, content_format, scorecard
from personascore.general.backend.store.store_testing import job as queued_job
from personascore.general.backend.store.wallet import BillingConflictError
from personascore.improvements.backend import writing
from personascore.improvements.backend.improvements_testing import hero, scripted
from personascore.improvements.backend.writing import (
    ALREADY_RUNNING,
    CARD_TWICE,
    NOTHING_JUDGED,
    NOTHING_WRITTEN,
    OUTAGE,
    TASK,
    UNEXPECTED,
    AiImprovementRequest,
    ImprovementRefusedError,
    Workbench,
    ai_improvement_task,
    execute_ai_improvement,
    planned_gradings,
    price,
    start_ai_improvement,
)
from personascore.ontology.backend.enums import ImprovementSize, JobKind, JobState

pytestmark = [pytest.mark.record_store, pytest.mark.component]

SETTINGS = Settings()
FORMAT = ContentFormatDefinition.model_validate(content_format().model_dump())
OWN = {"headline": "Analytics for shops", "subheadline": "See your numbers."}


def _request(**fields: Any) -> AiImprovementRequest:
    base: dict[str, Any] = {
        "request_id": "req-1",
        "name": "Home page hero",
        "goal": "Make a head of product read on.",
        "format": FORMAT.model_dump(),
        "scorecard_revision_ids": ["card_1"],
        "size": "quick",
    }
    return AiImprovementRequest.model_validate(base | fields)


async def _ready(store: Store, scores: int = 100) -> None:
    """The sample scorecard and enough scores to run a quick improvement."""
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    await store.wallet.open(SCOPE.workspace)
    await store.wallet.post(SCOPE.workspace, "purchase-test", "purchase", scores)


async def _balance(store: Store) -> Decimal:
    return (await store.wallet.open(SCOPE.workspace)).balance


async def _run(store: Store, script) -> None:
    opt = (await store.improvements.list(SCOPE))[0]
    await execute_ai_improvement(Workbench(store, script.llm, SETTINGS), SCOPE, opt.id)


async def _state(store: Store):
    opt = (await store.improvements.list(SCOPE))[0]
    assert opt.plan.job_id is not None
    job = await store.jobs.get(SCOPE, opt.plan.job_id)
    assert job is not None
    return opt, job, await store.improvement_versions.for_improvement(SCOPE, opt.id)


# ---------------------------------------------------------------------------- pricing and starting


@pytest.mark.parametrize(("size", "own", "expected"), [("quick", False, 11), ("quick", True, 13), ("thorough", True, 35)])
async def test_the_price_is_one_score_for_every_grading_planned(store: Store, project: Project, size, own, expected):
    """Every version once, the founder's version with them, then the finalists and that version once more."""
    await _ready(store)
    quote = await price(store, SETTINGS, SCOPE, ["card_1"], ImprovementSize(size), has_starting=own)
    assert (quote.maximum, quote.gradings, quote.action) == (expected, expected, "improve")
    assert await _balance(store) == 108


async def test_each_scorecard_grades_every_version_so_more_scorecards_multiply_the_gradings(store: Store, project: Project):
    await _ready(store)
    await store.scorecards.insert(SCOPE, scorecard("card_2", scorecard_id="scl_2", name="Buyers", template=None))
    await store.scorecards.insert(SCOPE, scorecard("card_3", scorecard_id="scl_3", name="Cold visitor", template=None))
    chosen = ["card_3", "card_1", "card_2"]
    terms = await writing.resolve_terms(store, SCOPE, chosen, ImprovementSize.quick, has_starting=False)
    # Pinned in the order chosen, each with the name it had at the start.
    assert [(c.scorecard_revision_id, c.name) for c in terms.cards] == [
        ("card_3", "Cold visitor"),
        ("card_1", "First impression"),
        ("card_2", "Buyers"),
    ]
    assert terms.gradings == planned_gradings(3, ImprovementSize.quick, has_starting=False) == 3 * 11


async def test_starting_records_the_improvement_holds_its_price_and_queues_the_work(store: Store, project: Project):
    await _ready(store)
    work.set_queue(queue := work.MemoryQueue())
    opt, job = await start_ai_improvement(store, SETTINGS, project, USER_ID, _request(starting=OWN))
    assert (opt.plan.rounds, opt.plan.per_round, opt.plan.finalists, opt.plan.size) == (2, 4, 3, "quick")
    assert [(c.scorecard_revision_id, c.name) for c in opt.cards] == [("card_1", "First impression")]
    assert (job.kind, job.target_id, job.total, job.state) == (JobKind.ai_improvement, opt.id, 13, JobState.queued)
    assert await _balance(store) == 108 - 13
    # The founder's version is a version from the start, so it is judged beside the rest.
    own = await store.improvement_versions.for_improvement(SCOPE, opt.id)
    assert [(c.id, c.round, c.origin, c.content) for c in own] == [(opt.starting_version_id, 0, "starting", OWN)]
    payload = {"workspace_id": WORKSPACE_ID, "project_id": PROJECT_ID, "improvement_id": opt.id}
    assert [(t.name, t.payload) for t in queue.tasks] == [(TASK, payload)]


async def test_a_repeated_request_starts_one_improvement_and_holds_its_price_once(store: Store, project: Project):
    await _ready(store)
    work.set_queue(queue := work.MemoryQueue())
    first, _ = await start_ai_improvement(store, SETTINGS, project, USER_ID, _request())
    again, _ = await start_ai_improvement(store, SETTINGS, project, USER_ID, _request())
    assert first.id == again.id
    assert (len(queue.tasks), await _balance(store)) == (1, 108 - 11)


async def test_an_improvement_that_cannot_run_is_refused_before_anything_is_held(store: Store, project: Project):
    await _ready(store)
    work.set_queue(work.MemoryQueue())
    refusals: list[tuple[dict[str, Any], str]] = [
        ({"starting": {"headline": "x" * 61, "subheadline": "Fine."}}, "does not fit the format. Headline is 61"),
        ({"scorecard_revision_ids": ["card_missing"]}, "unavailable or has a newer revision"),
        ({"scorecard_revision_ids": ["card_old"]}, "unavailable or has a newer revision"),
        ({"scorecard_revision_ids": ["card_shelved"]}, "unavailable"),
    ]
    # A revision that has been edited since, and a card that was archived, are not what the founder is looking at.
    await store.scorecards.insert(SCOPE, scorecard("card_old", scorecard_id="scl_2", template=None))
    await store.scorecards.insert(SCOPE, scorecard("card_new", scorecard_id="scl_2", revision_number=2, template=None))
    await store.scorecards.insert(SCOPE, scorecard("card_shelved", scorecard_id="scl_3", archived=True, template=None))
    with pytest.raises(ValueError, match=CARD_TWICE):
        _request(scorecard_revision_ids=["card_1", "card_1"])
    for change, reason in refusals:
        with pytest.raises(ImprovementRefusedError, match=reason):
            await start_ai_improvement(store, SETTINGS, project, USER_ID, _request(**change))
    assert (await store.improvements.list(SCOPE), await _balance(store)) == ([], 108)


async def test_one_improvement_runs_at_a_time_and_the_day_s_are_capped(store: Store, project: Project):
    await _ready(store)
    work.set_queue(work.MemoryQueue())
    _, job = await start_ai_improvement(store, SETTINGS, project, USER_ID, _request())
    with pytest.raises(ImprovementRefusedError, match=ALREADY_RUNNING):
        await start_ai_improvement(store, SETTINGS, project, USER_ID, _request(request_id="req-2"))
    await store.jobs.update(SCOPE, job.id, JobPatch(state=JobState.done))
    capped = Settings(max_ai_improvements_per_day=1)
    with pytest.raises(ImprovementRefusedError, match="1 AI improvements in the last 24 hours"):
        await start_ai_improvement(store, capped, project, USER_ID, _request(request_id="req-3"))


async def test_too_few_credits_refuses_the_start_and_leaves_nothing_behind(store: Store, project: Project):
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    work.set_queue(queue := work.MemoryQueue())
    with pytest.raises(BillingConflictError, match="3 more credits"):
        await start_ai_improvement(store, SETTINGS, project, USER_ID, _request())
    assert (await store.improvements.list(SCOPE), queue.tasks) == ([], [])


async def test_a_quote_for_other_terms_cannot_start_this_improvement(store: Store, project: Project):
    await _ready(store)
    work.set_queue(work.MemoryQueue())
    quote = await price(store, SETTINGS, SCOPE, ["card_1"], ImprovementSize.quick, has_starting=False)
    with pytest.raises(BillingConflictError, match="Refresh"):
        await start_ai_improvement(store, SETTINGS, project, USER_ID, _request(size="thorough", quote_id=quote.id))
    opt, _ = await start_ai_improvement(store, SETTINGS, project, USER_ID, _request(quote_id=quote.id))
    assert opt.plan.job_id == quote.job_id
    assert opt.plan.job_id != quote.id


# ---------------------------------------------------------------------------- the job


ROUND_1 = [
    hero("Dashboards for shops"),
    hero("Know your numbers"),
    hero("Stop guessing"),
    hero("Reports that write themselves"),
]
ROUND_2 = [
    hero("Know your shop's numbers by nine"),
    hero("Stop guessing what sold"),
    hero("Numbers, not hunches"),
    hero("Your shop, at a glance"),
]


async def _started(store: Store, project: Project, **fields: Any) -> None:
    await _ready(store)
    work.set_queue(work.MemoryQueue())
    await start_ai_improvement(store, SETTINGS, project, USER_ID, _request(**fields))


async def test_a_run_writes_each_round_judges_it_checks_the_best_and_charges_what_was_graded(store: Store, project: Project):
    await _started(store, project, starting=OWN)
    scores = {
        "Analytics for shops": 40,
        "Know your numbers": 70,
        "Know your shop's numbers by nine": [85, 75],
        "Stop guessing": 60,
    }
    script = scripted([ROUND_1, ROUND_2], scores, store=store)
    await _run(store, script)
    opt, job, versions = await _state(store)
    assert (job.state, job.error, opt.plan.rounds_done, opt.plan.final_check_completed) == (JobState.done, None, 2, True)
    by_headline = {c.content["headline"]: c for c in versions}
    assert len(versions) == 9 and [c.round for c in versions] == [0, 1, 1, 1, 1, 2, 2, 2, 2]
    # The winner was graded twice and its score is the mean of the two, with their spread as its range.
    best = by_headline["Know your shop's numbers by nine"]
    assert (opt.best_version_id, best.score, best.low, best.high, best.check_scores) == (
        best.id,
        80.0,
        75.0,
        85.0,
        [85.0, 75.0],
    )
    assert opt.best_score == 80.0
    assert [g.check for g in best.gradings] == [1, 2]
    # The founder's version is checked again too, though it was not among the best.
    own = by_headline["Analytics for shops"]
    assert (own.origin, own.check_scores) == ("starting", [40.0, 40.0])
    # Round two was written from the best of round one, their scores and what the judges said.
    assert (best.origin, by_headline["Know your numbers"].origin) == ("refined", "fresh")
    assert by_headline["Know your numbers"].id in best.parent_ids
    assert '"score_out_of_100": 70.0' in script.written[1] and "Sharpen relevance." in script.written[1]
    assert "best_versions_so_far" not in script.written[0]
    # Nine versions graded once, then three finalists and the founder's version once more.
    assert (len(script.judged), job.done, job.total) == (13, 13, 13)
    assert await _balance(store) == 108 - 13


async def test_a_version_that_was_lucky_once_loses_to_a_steady_one_in_the_final_check(store: Store, project: Project):
    """The winner is never chosen on one grading: the highest of many noisy scores overstates its version."""
    await _started(store, project)
    scores = {"Stop guessing": [95, 45], "Know your numbers": [80, 80], "Dashboards for shops": 60}
    await _run(store, scripted([ROUND_1, []], scores, store=store))
    opt, job, versions = await _state(store)
    by_headline = {c.content["headline"]: c for c in versions}
    assert job.state == JobState.done
    assert by_headline["Stop guessing"].score == 70.0
    assert opt.best_version_id == by_headline["Know your numbers"].id
    # A version that was not checked again cannot win on its one grading.
    assert len(by_headline["Reports that write themselves"].check_scores) == 1


async def test_a_short_round_goes_on_and_only_what_was_graded_is_charged(store: Store, project: Project):
    await _started(store, project)
    script = scripted([ROUND_1[:2], "not JSON", "still not JSON"], {"Know your numbers": 70}, store=store)
    await _run(store, script)
    opt, job, versions = await _state(store)
    assert (job.state, opt.plan.rounds_done, len(versions)) == (JobState.done, 2, 2)
    # Two versions graded once and, as the only finalists, once more: 4 of the 11 held.
    assert (job.done, job.total, await _balance(store)) == (4, 4, 108 - 4)


async def test_a_first_round_with_nothing_that_fits_fails_and_gives_every_score_back(store: Store, project: Project):
    await _started(store, project)
    too_long = [hero("x" * 61), hero("y" * 61)]
    await _run(store, scripted([too_long, too_long], {}, store=store))
    opt, job, versions = await _state(store)
    assert (job.state, job.error, versions, opt.best_version_id) == (JobState.failed, NOTHING_WRITTEN, [], None)
    assert await _balance(store) == 108


async def test_an_outage_ends_the_job_with_the_outage_message_and_refunds_what_was_not_graded(
    store: Store, project: Project
):
    await _started(store, project)
    await _run(store, scripted([ROUND_1], {}, store=store, judge_down=True))
    _, job, versions = await _state(store)
    assert (job.state, job.error) == (JobState.failed, OUTAGE)
    assert len(versions) == 4 and all(c.score is None for c in versions)
    assert await _balance(store) == 108


async def test_gradings_that_never_give_a_usable_answer_fail_the_job(store: Store, project: Project):
    await _started(store, project)
    # The card asks about relevance and proof; a judge that answers other questions is rejected every time.
    await _run(store, scripted([ROUND_1, ROUND_2], {}, store=store, criteria=["other"]))
    _, job, _ = await _state(store)
    assert (job.state, job.error) == (JobState.failed, NOTHING_JUDGED)
    assert await _balance(store) == 108


async def test_a_removed_scorecard_or_project_fails_the_job_with_its_reason(store: Store, project: Project):
    await _ready(store)
    await store.improvements.insert(SCOPE, ai_improvement("imp_1", job_id="job_x"))
    await store.jobs.insert(SCOPE, queued_job("job_x", kind=JobKind.ai_improvement, target_id="imp_1"))
    await store.scorecards.delete(SCOPE, "card_1")
    await _run(store, scripted([ROUND_1], {}, store=store))
    _, job, _ = await _state(store)
    assert (job.state, job.error) == (JobState.failed, writing.CARD_GONE)


async def test_something_unexpected_ends_the_job_with_a_plain_message(store: Store, project: Project, monkeypatch):
    await _started(store, project)

    async def broken(*_: object, **__: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(writing, "write", broken)
    await _run(store, scripted([ROUND_1], {}, store=store))
    _, job, _ = await _state(store)
    assert (job.state, job.error) == (JobState.failed, UNEXPECTED)


async def test_a_second_delivery_of_a_finished_improvement_does_nothing(store: Store, project: Project):
    await _started(store, project)
    await _run(store, scripted([ROUND_1, ROUND_2], {}, store=store))
    again = scripted([ROUND_1], {}, store=store)
    await _run(store, again)
    _, _, versions = await _state(store)
    assert (again.written, again.judged, len(versions)) == ([], [], 8)


async def test_the_queued_task_runs_under_a_lease_and_ignores_an_unknown_improvement(
    store: Store, project: Project, monkeypatch
):
    await _started(store, project)
    opt, _, _ = await _state(store)
    ran: list[str] = []

    async def fake(bench: Workbench, scope, improvement_id: str) -> None:
        ran.append(improvement_id)
        assert await store.leases.live(f"improvement:{improvement_id}")

    monkeypatch.setattr(writing, "Store", lambda: store)
    monkeypatch.setattr(writing, "execute_ai_improvement", fake)
    await ai_improvement_task(WORKSPACE_ID, PROJECT_ID, opt.id)
    await ai_improvement_task(WORKSPACE_ID, PROJECT_ID, "imp_missing")
    assert ran == [opt.id]
