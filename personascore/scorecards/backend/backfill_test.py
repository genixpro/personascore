"""Backfill appends a calibrated revision while preserving historically graded content."""

import pytest

from personascore.general.backend.config import Settings
from personascore.general.backend.llm.llm_testing import replying
from personascore.general.backend.store.scorecards import CalibrationAttempt, CalibrationRecord
from personascore.general.backend.store.store_testing import SCOPE, scorecard
from personascore.scorecards.backend import drafts
from personascore.scorecards.backend.backfill import backfill
from personascore.scorecards.backend.drafts import (
    DraftRequest,
    ProposedAnchor,
    ProposedCard,
    ProposedCriterion,
    execute_draft,
)
from personascore.scorecards.backend.rubrics import FIRST_IMPRESSION


@pytest.mark.component
@pytest.mark.record_store
@pytest.mark.parametrize("previous_policy", [None, 1])
async def test_backfill_keeps_old_revisions_and_only_queues_pending_work(
    store, project, queue, monkeypatch, previous_policy
):
    """Dry runs write no jobs, and an already upgraded scorecard_id is skipped on a later inventory."""
    previous = CalibrationRecord(policy=1, rubric_version=1, outcome="passed") if previous_policy else None
    old = await store.scorecards.insert(
        SCOPE, scorecard("card_old", archived=True, criteria=FIRST_IMPRESSION, calibration=previous)
    )
    settings = Settings()
    assert await backfill(store, settings, SCOPE.workspace_id, apply=False, limit=1) == (1, 0)
    assert await backfill(store, settings, SCOPE.workspace_id, apply=True, limit=1) == (1, 1)
    assert await backfill(store, settings, SCOPE.workspace_id, apply=True, limit=1) == (1, 0)
    (task,) = queue.named(drafts.TASK)
    proposal = ProposedCard(
        criteria=[
            ProposedCriterion(
                id=c.id,
                title="Evidence quality",
                weight=99,
                anchors=[ProposedAnchor(score=a.score, text=a.text) for a in FIRST_IMPRESSION[0].anchors],
            )
            for c in old.criteria
        ]
    )

    async def assess(llm, model, criteria, context, number, *, cache):
        return CalibrationAttempt(round=number, score=90)

    monkeypatch.setattr(drafts, "assess", assess)
    llm, _ = replying(proposal, store=store)
    await execute_draft(
        store,
        llm,
        settings,
        SCOPE,
        task.payload["job_id"],
        request=DraftRequest.model_validate_json(task.payload["request"]),
        backfill=True,
    )
    assert await backfill(store, settings, SCOPE.workspace_id, apply=False, limit=1) == (0, 0)
    newest = await store.scorecards.current(SCOPE, old.scorecard_id)
    assert newest is not None and newest.revision_number == old.revision_number + 1 and newest.archived
    assert [(c.id, c.weight) for c in newest.criteria] == [(c.id, c.weight) for c in old.criteria]
    assert all(c.title == "Evidence quality" for c in newest.criteria)
    assert all(len(c.anchors) == 16 for c in newest.criteria)
    assert (await store.scorecards.get(SCOPE, old.id)) == old


@pytest.mark.unit
def test_backfill_entry_point_uses_explicit_scope_and_limit(monkeypatch):
    """The worker can run the same inventory command as the pscore wrapper."""
    import sys
    from unittest.mock import AsyncMock

    from personascore.scorecards.backend import backfill as module

    run = AsyncMock()
    monkeypatch.setattr(module, "run", run)
    monkeypatch.setattr(sys, "argv", ["calibrate-scorecards", "--workspace", "workspace_example", "--limit", "3", "--apply"])
    module.main()
    run.assert_awaited_once_with("workspace_example", apply=True, limit=3)


@pytest.mark.unit
async def test_in_process_backfill_drains_queued_work_before_exit(monkeypatch, capsys):
    """A local invocation must finish work before closing its event loop."""
    from unittest.mock import AsyncMock, Mock

    from personascore.scorecards.backend import backfill as module

    drained = AsyncMock()
    closed = AsyncMock()
    queue = Mock(run=drained)
    select_queue = Mock()
    enqueue = AsyncMock(return_value=(2, 1))
    monkeypatch.setattr(module, "Store", Mock())
    monkeypatch.setattr(module, "backfill", enqueue)
    monkeypatch.setattr(module, "get_settings", lambda: Settings(task_queue_backend="in_process"))
    monkeypatch.setattr(module, "MemoryQueue", lambda: queue)
    monkeypatch.setattr(module, "set_queue", select_queue)
    monkeypatch.setattr(module, "close_clients", closed)
    await module.run("workspace_example", apply=True, limit=1)
    drained.assert_awaited_once()
    closed.assert_awaited_once()
    assert select_queue.call_args_list[0].args == (queue,)
    assert select_queue.call_args.args == (None,)
    assert "Pending at start: 2. Queued: 1." in capsys.readouterr().out


@pytest.mark.component
@pytest.mark.record_store
@pytest.mark.parametrize("already_calibrated", [True, False])
async def test_delayed_backfill_yields_to_a_newer_revision(store, project, queue, already_calibrated):
    """A skipped backfill never retargets a founder's newer revision on its own."""
    from personascore.scorecards.backend.templates import template_calibration

    old = await store.scorecards.insert(SCOPE, scorecard("card_old"))
    settings = Settings()
    assert await backfill(store, settings, SCOPE.workspace_id, apply=True, limit=1) == (1, 1)
    (task,) = queue.named(drafts.TASK)
    edits: dict[str, object] = {"name": "Updated independently"}
    if already_calibrated:
        edits.update(criteria=FIRST_IMPRESSION, calibration=template_calibration())
    newer = await store.scorecards.revise(SCOPE, old, old.content().model_copy(update=edits))
    llm, seen = replying("unused", store=store)
    await execute_draft(
        store,
        llm,
        settings,
        SCOPE,
        task.payload["job_id"],
        request=DraftRequest.model_validate_json(task.payload["request"]),
        backfill=True,
    )
    job = await store.jobs.get(SCOPE, task.payload["job_id"])
    assert job is not None and job.state == ("done" if already_calibrated else "failed")
    assert not seen and (await store.scorecards.current(SCOPE, old.scorecard_id)) == newer


@pytest.mark.component
@pytest.mark.record_store
async def test_backfill_cannot_overwrite_a_rename_while_calibrating(store, project, queue, monkeypatch):
    """A rewrite that loses a revision race leaves the new current rubric pending."""
    old = await store.scorecards.insert(SCOPE, scorecard("card_old"))
    settings = Settings()
    await backfill(store, settings, SCOPE.workspace_id, apply=True, limit=1)
    (task,) = queue.named(drafts.TASK)

    async def calibrate(*args, **kwargs):
        from personascore.scorecards.backend.templates import template_calibration

        await store.scorecards.revise(SCOPE, old, old.content().model_copy(update={"name": "Renamed"}))
        return FIRST_IMPRESSION, template_calibration()

    monkeypatch.setattr(drafts, "_calibrate", calibrate)
    llm, _ = replying("unused", store=store)
    await execute_draft(
        store,
        llm,
        settings,
        SCOPE,
        task.payload["job_id"],
        request=DraftRequest.model_validate_json(task.payload["request"]),
        backfill=True,
    )
    job = await store.jobs.get(SCOPE, task.payload["job_id"])
    newest = await store.scorecards.current(SCOPE, old.scorecard_id)
    assert job is not None and job.state == "failed"
    assert newest is not None and newest.name == "Renamed"
    assert newest.calibration is None and await store.scorecards.count(SCOPE) == 2


@pytest.mark.unit
async def test_cloud_backfill_waits_for_a_primary_before_the_inventory(monkeypatch):
    """A Cloud Run worker can start before its VPC route to MongoDB is ready."""
    from unittest.mock import AsyncMock, Mock

    from personascore.scorecards.backend import backfill as module

    ready = AsyncMock(side_effect=[False, True])
    pause = AsyncMock()
    monkeypatch.setattr(module, "Store", Mock())
    monkeypatch.setattr(
        module, "get_settings", lambda: Settings(runtime_environment="cloud", task_queue_backend="cloud_tasks")
    )
    monkeypatch.setattr(module, "database_ready", ready, raising=False)
    monkeypatch.setattr(module.asyncio, "sleep", pause)
    monkeypatch.setattr(module, "close_clients", AsyncMock())

    async def inventory(*args, **kwargs):
        assert ready.await_count == 2
        return 0, 0

    monkeypatch.setattr(module, "backfill", inventory)
    await module.run(None, apply=False, limit=1)
    pause.assert_awaited_once()
