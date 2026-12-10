"""The score history reads one row per job, joining a job's reservation to its settlement for display.

The ledger keeps both entries (store/wallet.py); these tests hold the founder-facing reading of it: what ran,
where, and what it cost, with nothing counted twice and no job lost between pages.
"""

import pytest

from personascore.general.backend.billing.activity import activity
from personascore.general.backend.billing.billing_testing import fund
from personascore.general.backend.billing.usage import settle
from personascore.general.backend.config import Settings
from personascore.general.backend.store.jobs import JobPatch
from personascore.general.backend.store.store_testing import SCOPE, evaluation, persona, research, scorecard
from personascore.ontology.backend.enums import JobState
from personascore.personas.backend.research import start_research
from personascore.scorecards.backend.runs import start_run

pytestmark = [pytest.mark.component, pytest.mark.record_store]
SETTINGS = Settings()


async def _cards(store):
    """Two scorecards in the test project to score against."""
    for key in ("a", "b"):
        await store.scorecards.insert(SCOPE, scorecard(f"card_{key}", scorecard_id=f"scl_{key}"))


async def _score(store, project, *, delivered: list[int]):
    """Score both cards, save evaluations with `delivered` repeats, finish and settle it; return the job id."""
    run, job = await start_run(store, SETTINGS, project, "user", None, scorecard_revision_ids=["card_a", "card_b"])
    for i, repeats in enumerate(delivered):
        card = ("card_a", "card_b")[i]
        await store.scorecard_evaluations.insert(
            SCOPE, evaluation(f"eval_{run.id}_{i}", run_id=run.id, scorecard_revision_id=card, sample_scores=[50] * repeats)
        )
    await store.jobs.update(SCOPE, job.id, JobPatch(state=JobState.done))
    await settle(store, SCOPE, job.id)
    return job.id


async def test_a_finished_job_is_one_row_with_its_net_cost_and_returned_scores(store, project):
    """A reservation and its settlement become one row: what ran, in which project, used and returned."""
    await fund(store, SCOPE.workspace, 20)
    await _cards(store)
    job_id = await _score(store, project, delivered=[9])
    rows = await activity(store, SCOPE.workspace)
    jobs = [row for row in rows if row.kind == "job"]
    assert len(jobs) == 1
    row = jobs[0]
    reserved = 2
    assert (row.job_id, row.action, row.subject, row.project_id, row.project_name) == (
        job_id,
        "score",
        "https://acme.example",
        project.id,
        "Acme onboarding",
    )
    assert (row.settled, row.credit_change, row.returned_credits) == (True, -1, reserved - 1)


async def test_a_running_job_shows_the_scores_it_holds(store, project):
    """Before settlement the row is the hold, so the balance the founder sees is explained."""
    await _cards(store)
    await start_run(store, SETTINGS, project, "user", None, scorecard_revision_ids=["card_a"])
    (row,) = [row for row in await activity(store, SCOPE.workspace) if row.kind == "job"]
    assert (row.settled, row.credit_change, row.returned_credits) == (False, -1, 0)


async def test_research_names_its_persona_and_says_when_it_was_free(store, project):
    """Research rows name the persona researched, not its id, and mark the starter research as free."""
    person = await store.personas.insert(SCOPE, persona(name="Procurement manager"))
    job = await start_research(store, SETTINGS, person, "user")
    await store.research.insert(SCOPE, research(job_id=job.id))
    await store.jobs.update(SCOPE, job.id, JobPatch(state=JobState.done))
    await settle(store, SCOPE, job.id)
    (row,) = [row for row in await activity(store, SCOPE.workspace) if row.kind == "job"]
    assert (row.action, row.subject, row.free, row.credit_change) == ("research", "Procurement manager", True, 0)


async def test_grants_and_purchases_are_rows_of_their_own(store, project):
    """Scores added to the workspace read as added, with no project."""
    await fund(store, SCOPE.workspace, 100)
    rows = await activity(store, SCOPE.workspace)
    assert [(row.kind, row.credit_change, row.project_id) for row in rows] == [("purchase", 100, None), ("grant", 8, None)]


async def test_paging_back_neither_repeats_nor_skips_a_job(store, project):
    """The cursor is the oldest row's sequence, and settlements never take a place on a page."""
    await fund(store, SCOPE.workspace, 100)
    await _cards(store)
    for _ in range(3):
        await _score(store, project, delivered=[9])
    first = await activity(store, SCOPE.workspace, limit=2)
    rest = await activity(store, SCOPE.workspace, limit=10, before=first[-1].sequence)
    seen = [row.job_id or row.kind for row in first + rest]
    assert len(seen) == len(set(seen)) == 5
