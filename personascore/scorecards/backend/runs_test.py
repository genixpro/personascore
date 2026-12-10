"""Scoring runs: launch, one shared capture and independent results.

The capturer is a fake and the model a double that gives scripted grades in turn; nothing here opens a browser or
reaches a model. Each first-impression card is graded twice.
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from pydantic_ai import BinaryContent
from pydantic_ai.messages import UserPromptPart

from personascore.conftest import PROJECT_ID, USER_ID, WORKSPACE_ID
from personascore.general.backend import work
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.batch_model import BatchRow
from personascore.general.backend.llm.llm_testing import FakeVertex, message, replying, unreachable
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.llm.vertex_batch import BatchManifest
from personascore.general.backend.store import LocalFileStore, Store
from personascore.general.backend.store.projects import Product, Project
from personascore.general.backend.store.score_runs import RunPatch
from personascore.general.backend.store.scorecards import CardContent, ScorecardAuthoringSource
from personascore.general.backend.store.store_testing import (
    SCOPE,
    committee,
    evaluation,
    job,
    persona,
    research,
    score_run,
    scorecard,
)
from personascore.general.backend.work.jobs import INTERRUPTED, JOB_LIMIT
from personascore.ontology.backend.enums import (
    CaptureOutcome,
    CardOrigin,
    CardTemplate,
    JobKind,
    JobState,
    ScorecardSourceKind,
    Viewport,
)
from personascore.ontology.backend.stored import now
from personascore.scorecards.backend import runs
from personascore.scorecards.backend.grading import Finding, Grade
from personascore.scorecards.backend.runs import (
    OUTAGE,
    TASK,
    UNEXPECTED,
    RunRefusedError,
    Workbench,
    execute_run,
    score_run_task,
    start_run,
)
from personascore.scorecards.backend.templates import template_criteria
from personascore.sites.backend.capture import take_capture
from personascore.sites.backend.capture_testing import FakeCapturer, captured

pytestmark = [pytest.mark.record_store, pytest.mark.component]

CRITERIA = [c.id for c in template_criteria(CardTemplate.first_impression)]
SETTINGS = Settings(grading_criteria_per_call=len(CRITERIA))
BATCHED = Settings(grading_batch_min_cards=1)
"""Settings under which every Standard run, however small, takes the provider-batch route."""


def _grade(score: int, *, page: int = 1) -> Grade:
    """A complete grade of the first-impression card giving every criterion `score`."""
    return Grade(
        findings=[
            Finding(criterion=c, score=score, page=page, evidence=f"Seen for {c}.", improvement=f"Improve {c}.")
            for c in CRITERIA
        ]
    )


async def _two_personas(store: Store) -> None:
    await store.personas.insert(SCOPE, persona("per_1", name="Head of Product", default_committee_weight=3))
    await store.personas.insert(SCOPE, persona("per_2", name="Security reviewer", default_committee_weight=1))


async def _two_cards(store: Store) -> None:
    """Create two first-impression cards in distinct scorecard_ids_by_revision."""
    for number in (1, 2):
        await store.scorecards.insert(
            SCOPE,
            scorecard(
                f"card_{number}", scorecard_id=f"scl_{number}", criteria=template_criteria(CardTemplate.first_impression)
            ),
        )


async def _started(store: Store, project: Project, settings: Settings = SETTINGS) -> str:
    """Two personas and a run asked for; returns the run's id."""
    await _two_cards(store)
    run, _ = await start_run(store, settings, project, USER_ID, None, scorecard_revision_ids=["card_1", "card_2"])
    return run.id


async def _job(store: Store, run_id: str):
    run = await store.score_runs.get(SCOPE, run_id)
    assert run is not None
    found = await store.jobs.get(SCOPE, run.job_id)
    assert found is not None
    return run, found


# ---------------------------------------------------------------------------- starting a run


async def test_starting_a_run_records_it_with_a_queued_job_and_queues_the_task(
    store: Store, project: Project, queue: work.MemoryQueue
):
    await _two_cards(store)
    run, started = await start_run(store, SETTINGS, project, USER_ID, None, scorecard_revision_ids=["card_1", "card_2"])
    assert run.url == "https://acme.example", "the project's own website when no page is named"
    assert run.scorecard_revision_ids == ["card_1", "card_2"]
    assert (started.state, started.kind, started.target_id) == (JobState.queued, JobKind.score_run, run.id)
    assert (started.done, started.total) == (0, 3), "one step for the capture and one per card"
    assert await store.score_runs.get(SCOPE, run.id) == run
    (task,) = queue.named(TASK)
    assert task.payload == {"workspace_id": WORKSPACE_ID, "project_id": PROJECT_ID, "run_id": run.id}
    assert [e["topics"] for e in await store.events.since(PROJECT_ID, 0, 10)] == [["jobs", "score_runs"]]


@pytest.mark.parametrize(("cards", "batched"), [(2, False), (3, True)])
async def test_only_a_large_standard_run_waits_for_provider_batches(
    store: Store, project: Project, cards: int, batched: bool
):
    """Someone waiting on a few cards gets on-demand grades; a large Standard run takes the cheaper batch route."""
    for number in range(1, cards + 1):
        await store.scorecards.insert(
            SCOPE,
            scorecard(
                f"card_{number}", scorecard_id=f"scl_{number}", criteria=template_criteria(CardTemplate.first_impression)
            ),
        )
    settings = Settings(grading_batch_min_cards=3)
    ids = [f"card_{number}" for number in range(1, cards + 1)]
    _, started = await start_run(store, settings, project, USER_ID, None, scorecard_revision_ids=ids)
    assert (started.batch_deadline is not None) is batched


async def test_a_named_page_is_scored_instead_of_the_project_s_website(store: Store, project: Project):
    await _two_cards(store)
    run, _ = await start_run(
        store, SETTINGS, project, USER_ID, "https://rival.example/pricing", scorecard_revision_ids=["card_1"]
    )
    assert run.url == "https://rival.example/pricing"


async def test_a_run_needs_a_page_that_is_a_public_web_address(store: Store, project: Project, queue: work.MemoryQueue):
    await _two_cards(store)
    bare = Project(id="proj_bare", workspace_id=WORKSPACE_ID, name="No site", product=Product(), created_by=USER_ID)
    await store.projects.insert(bare.scope.workspace, bare)
    await store.personas.insert(bare.scope, persona("per_9", project_id="proj_bare"))
    with pytest.raises(RunRefusedError, match="Give the address"):
        await start_run(store, SETTINGS, bare, USER_ID, None, scorecard_revision_ids=[])
    for private in ("http://127.0.0.1:8470/api/health", "http://10.0.0.5/", "https://user:pw@acme.example/"):
        with pytest.raises(RunRefusedError):
            await start_run(store, SETTINGS, project, USER_ID, private, scorecard_revision_ids=["card_1"])
    assert queue.tasks == []
    assert await store.score_runs.count(SCOPE) == 0


async def test_a_run_needs_at_least_one_scorecard(store: Store, project: Project):
    with pytest.raises(RunRefusedError, match="Choose between"):
        await start_run(store, SETTINGS, project, USER_ID, None, scorecard_revision_ids=[])


async def test_only_one_run_at_a_time_per_project(store: Store, project: Project, queue: work.MemoryQueue):
    await _started(store, project)
    with pytest.raises(RunRefusedError, match="already under way"):
        await start_run(store, SETTINGS, project, USER_ID, None, scorecard_revision_ids=["card_1", "card_2"])
    assert len(queue.named(TASK)) == 1


async def test_a_run_left_unfinished_past_the_limit_no_longer_blocks_the_project(store: Store, project: Project):
    await _two_cards(store)
    stale = job("job_stale", state=JobState.running, created_at=now() - JOB_LIMIT - timedelta(minutes=1))
    await store.jobs.insert(SCOPE, stale)
    run, _ = await start_run(store, SETTINGS, project, USER_ID, None, scorecard_revision_ids=["card_1", "card_2"])
    assert run.id
    expired = await store.jobs.get(SCOPE, "job_stale")
    assert expired is not None and (expired.state, expired.error) == (JobState.failed, INTERRUPTED)


async def test_the_organization_s_daily_cap_refuses_the_next_run(store: Store, project: Project):
    await _two_cards(store)
    await store.score_runs.insert(SCOPE, score_run("run_earlier", created_at=now() - timedelta(hours=2)))
    with pytest.raises(RunRefusedError, match="started 1 scoring runs in the last 24 hours"):
        await start_run(store, Settings(max_score_runs_per_day=1), project, USER_ID, None, scorecard_revision_ids=["card_1"])
    # A run from more than a day ago no longer counts.
    await store.score_runs.delete(SCOPE, "run_earlier")
    await store.score_runs.insert(SCOPE, score_run("run_earlier", created_at=now() - timedelta(hours=25)))
    await start_run(store, Settings(max_score_runs_per_day=1), project, USER_ID, None, scorecard_revision_ids=["card_1"])


# ---------------------------------------------------------------------------- doing the work


async def test_the_grader_is_sent_the_stored_capture(store: Store, files: LocalFileStore, project: Project):
    run_id = await _started(store, project)
    llm, seen = replying(*[_grade(60)] * 18, store=store)
    await execute_run(
        Workbench(store, files, llm, FakeCapturer(captured(pdf=b"%PDF-1.7 this page")), SETTINGS), SCOPE, run_id
    )
    (prompt,) = [p for p in seen[0][-1].parts if isinstance(p, UserPromptPart)]
    attached = prompt.content[1]
    assert isinstance(attached, BinaryContent) and attached.data == b"%PDF-1.7 this page"


async def test_a_page_that_refuses_capture_fails_the_run_with_the_reason_and_no_model_call(
    store: Store, files: LocalFileStore, project: Project
):
    run_id = await _started(store, project)
    refused = captured(outcome=CaptureOutcome.blocked, detail="The site turned the capture away (HTTP 403).", pdf=None)
    llm, seen = replying(store=store)
    await execute_run(Workbench(store, files, llm, FakeCapturer(refused), SETTINGS), SCOPE, run_id)
    run, failed = await _job(store, run_id)
    assert (failed.state, failed.error) == (JobState.failed, "The site turned the capture away (HTTP 403).")
    assert failed.finished_at is not None
    assert run.evidence_id is not None, "the refused capture is kept, so the run can show what happened"
    assert seen == [] and await store.scorecard_evaluations.for_run(SCOPE, run_id) == []
    assert all(result.score is None for result in run.cards)


async def test_a_model_outage_fails_the_run_and_says_the_page_is_not_at_fault(
    store: Store, files: LocalFileStore, project: Project
):
    run_id = await _started(store, project)
    await execute_run(Workbench(store, files, unreachable(), FakeCapturer(), SETTINGS), SCOPE, run_id)
    _, failed = await _job(store, run_id)
    assert (failed.state, failed.error) == (JobState.failed, OUTAGE)


async def test_one_cards_unusable_grading_does_not_lose_the_other_result(
    store: Store, files: LocalFileStore, project: Project
):
    run_id = await _started(store, project)
    bad = _grade(50, page=99)  # cites a page the three-frame capture does not have
    # The first card's samples and retries are unusable; the second card is scored normally.
    llm, _ = replying(*[bad] * 27, *[_grade(71)] * 9, store=store)
    await execute_run(Workbench(store, files, llm, FakeCapturer(), SETTINGS), SCOPE, run_id)
    run, done = await _job(store, run_id)
    first, second = await store.scorecard_evaluations.for_run(SCOPE, run_id)
    assert first.score is None and first.error is not None and "complete scorecard" in first.error
    assert second.score == 71.0
    assert done.state == JobState.done
    assert [result.score for result in run.cards] == [None, 71.0]


async def test_a_run_in_which_nobody_could_be_graded_fails(store: Store, files: LocalFileStore, project: Project):
    run_id = await _started(store, project)
    llm, _ = replying(*[_grade(50, page=99)] * 54, store=store)
    await execute_run(Workbench(store, files, llm, FakeCapturer(), SETTINGS), SCOPE, run_id)
    _, failed = await _job(store, run_id)
    assert failed.state == JobState.failed
    assert failed.error is not None and "No scorecard produced a score" in failed.error


async def test_a_removed_revision_does_not_lose_the_other_scorecard_evaluation(
    store: Store, files: LocalFileStore, project: Project
):
    run_id = await _started(store, project)
    await store.scorecards.delete(SCOPE, "card_1")
    llm, _ = replying(*[_grade(70)] * 9, store=store)
    await execute_run(Workbench(store, files, llm, FakeCapturer(), SETTINGS), SCOPE, run_id)
    run, done = await _job(store, run_id)
    assert done.state == JobState.done
    assert [(result.scorecard_revision_id, result.score, result.error) for result in run.cards] == [
        ("card_1", None, runs.CARD_GONE),
        ("card_2", 70, None),
    ]


async def test_an_unexpected_failure_ends_the_run_with_a_plain_message(
    store: Store, files: LocalFileStore, project: Project, monkeypatch: pytest.MonkeyPatch
):
    run_id = await _started(store, project)

    async def broken(*args: object, **kwargs: object):
        raise RuntimeError("disk full at /var/secret/path")

    monkeypatch.setattr(runs, "take_capture", broken)
    llm, _ = replying(store=store)
    await execute_run(Workbench(store, files, llm, FakeCapturer(), SETTINGS), SCOPE, run_id)
    _, failed = await _job(store, run_id)
    # The exception's own text goes to the log, never to the user.
    assert (failed.state, failed.error) == (JobState.failed, UNEXPECTED)


async def test_a_second_delivery_of_a_finished_run_changes_nothing(store: Store, files: LocalFileStore, project: Project):
    run_id = await _started(store, project)
    llm, _ = replying(*[_grade(60)] * 18, store=store)
    await execute_run(Workbench(store, files, llm, FakeCapturer(), SETTINGS), SCOPE, run_id)
    again = FakeCapturer()
    llm_again, seen = replying(store=store)
    await execute_run(Workbench(store, files, llm_again, again, SETTINGS), SCOPE, run_id)
    assert again.asked == [] and seen == []
    assert len(await store.scorecard_evaluations.for_run(SCOPE, run_id)) == 2
    assert await store.scoring_evidence.count(SCOPE) == 1


async def test_progress_reaches_the_project_s_event_stream_at_every_step(
    store: Store, files: LocalFileStore, project: Project
):
    run_id = await _started(store, project)
    before = await store.events.latest_seq(PROJECT_ID)
    llm, _ = replying(*[_grade(60)] * 18, store=store)
    await execute_run(Workbench(store, files, llm, FakeCapturer(), SETTINGS), SCOPE, run_id)
    topics = [set(e["topics"]) for e in await store.events.since(PROJECT_ID, before, 50)]
    assert {"score_runs", "jobs"} in topics
    # Started, captured, each persona begun and finished, and done: the browser is told at least that often.
    assert sum(1 for t in topics if "jobs" in t) >= 7


# ---------------------------------------------------------------------------- the task and the sweep


async def test_the_queued_task_runs_the_job_under_a_lease(
    store: Store, files: LocalFileStore, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    run_id = await _started(store, project, BATCHED)
    capturer = FakeCapturer()
    monkeypatch.setattr(runs, "Store", lambda: store)
    monkeypatch.setattr(runs, "get_files", lambda: files)
    monkeypatch.setattr(runs, "get_settings", lambda: SETTINGS)
    from personascore.general.backend.config import STANDARD_MODELS

    settings = Settings(gcp_project="test-project", vertex_access_token="test", openai_api_key="sk-test")
    monkeypatch.setattr("personascore.general.backend.llm.runtime.get_settings", lambda: settings)
    states = {model: BatchManifest() for model in STANDARD_MODELS}
    rounds: dict[str, list[str]] = {}
    clients: list[LlmRun] = []
    provider_running = False

    class Batch:
        """Fake the two native batch endpoints while using their real agent encoders and decoders."""

        def __init__(self, _settings, _scope, _run_id, model):
            self.name = model
            self.state = states[model]

        async def document(self, _pdf):
            return None

        async def ready(self):
            return not provider_running

        async def submit(self, requests):
            assert self.name not in rounds
            rounds[self.name] = list(requests.values())
            for key in requests:
                index = int(key.rsplit("-group-", 1)[1])
                grade = Grade(findings=[_grade(60).findings[index]]).model_dump_json()
                if self.name.startswith("gpt"):
                    response = {
                        "id": "resp_1",
                        "object": "response",
                        "created_at": 1,
                        "model": self.name,
                        "status": "completed",
                        "output": [
                            {
                                "id": "msg_1",
                                "type": "message",
                                "role": "assistant",
                                "status": "completed",
                                "content": [{"type": "output_text", "text": grade, "annotations": []}],
                            }
                        ],
                        "usage": {"input_tokens": 20, "output_tokens": 10, "total_tokens": 30},
                    }
                elif self.name.startswith("gemini"):
                    response = {
                        "candidates": [{"content": {"role": "model", "parts": [{"text": grade}]}, "finishReason": "STOP"}],
                        "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 10, "totalTokenCount": 30},
                    }
                else:
                    response = {**message(grade), "model": self.name}
                self.state.results[key] = BatchRow(custom_id=key, response=response)

        async def close(self):
            pass

    monkeypatch.setattr("personascore.general.backend.llm.grading_batches.VertexGradingBatch", Batch)
    monkeypatch.setattr("personascore.general.backend.llm.grading_batches.OpenAIGradingBatch", Batch)

    def llm_for(store, **kwargs):
        client = LlmRun(store, vertex=FakeVertex([]).client(), **kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr(runs, "LlmRun", llm_for)
    monkeypatch.setattr("personascore.sites.backend.browser.BrowserCapturer", lambda **kwargs: capturer)

    async with store.leases.hold(f"score_run:{run_id}"):
        # Another worker holds the run: this delivery is a duplicate and does nothing.
        await score_run_task(WORKSPACE_ID, PROJECT_ID, run_id)
    assert capturer.asked == []

    assert await queue.run() == 1
    assert (await _job(store, run_id))[1].active
    provider_running = True
    await score_run_task(WORKSPACE_ID, PROJECT_ID, run_id)
    assert not await store.scorecard_evaluations.for_run(SCOPE, run_id)
    provider_running = False
    await score_run_task(WORKSPACE_ID, PROJECT_ID, run_id)
    await score_run_task(WORKSPACE_ID, PROJECT_ID, run_id)
    _, done = await _job(store, run_id)
    assert done.state == JobState.done
    assert {name: len(rows) for name, rows in rounds.items()} == dict.fromkeys(STANDARD_MODELS, 6 * len(CRITERIA))
    assert all("application/pdf" in body for rows in rounds.values() for body in rows)
    assert all('"$defs"' not in body and '"$ref"' not in body for body in rounds["gemini-3.1-flash-lite"])
    assert len(capturer.asked) == 1
    assert all(client.closed for client in clients)
    calls = await store.llm_calls.for_job(done.id)
    assert len(calls) == 18 * len(CRITERIA)
    assert all(call.workspace_id == WORKSPACE_ID and call.project_id == PROJECT_ID for call in calls)
    assert done.cost_usd == round(sum(call.cost_usd or 0 for call in calls), 4)
    # A task for a run that no longer exists is a no-op, not an error for the queue to retry for ever.
    await score_run_task(WORKSPACE_ID, PROJECT_ID, "run_gone")


@pytest.mark.parametrize(("tier", "expected"), [("standard", 7), ("premium", 2)])
async def test_delivered_scoring_run_settles_the_selected_tier(store, project, files, tier, expected):
    """A complete job with a captured PDF and two accepted grades spends its quoted price."""
    settings = SETTINGS
    await _two_cards(store)
    run, _ = await start_run(store, settings, project, USER_ID, None, tier=tier, scorecard_revision_ids=["card_1"])
    llm, _ = replying(*[_grade(60)] * (9 if tier == "standard" else 2), store=store)
    await execute_run(Workbench(store, files, llm, FakeCapturer(), settings), SCOPE, run.id)
    wallet = await store.wallet.open(SCOPE.workspace)
    assert (wallet.kind, wallet.balance) == ("settle", expected)


# ---------------------------------------------------------------------------- scoring with a chosen scorecard


async def _card(store: Store, source: ScorecardAuthoringSource, *, request: str = "req-1", description: str | None = None):
    """A standalone first-impression card with this source, made the way the wizard makes one."""
    content = CardContent(
        name="Pricing page",
        description=description,
        authoring_source=source,
        template=CardTemplate.first_impression,
        criteria=template_criteria(CardTemplate.first_impression),
    )
    return await store.scorecards.create(SCOPE, request, content, CardOrigin.template)


async def test_panel_evaluates_each_saved_card_against_the_same_capture(
    store: Store, files: LocalFileStore, project: Project
):
    """Card sources do not determine the number of evaluations or the grader's context."""
    await _two_personas(store)
    based_on_personas = await _card(
        store,
        ScorecardAuthoringSource(kind=ScorecardSourceKind.personas, persona_ids=["per_1", "per_2"]),
        description="Buying readiness",
    )
    general = await _card(
        store, ScorecardAuthoringSource(kind=ScorecardSourceKind.none), request="general", description="First impression"
    )
    run, started = await start_run(
        store, SETTINGS, project, USER_ID, None, scorecard_revision_ids=[general.id, based_on_personas.id]
    )
    assert started.total == 3
    await store.research.insert(SCOPE, research("res_1", persona_id="per_1"))
    await store.personas.delete(SCOPE, "per_2")
    capturer = FakeCapturer()
    llm, seen = replying(*[_grade(72)] * 9, *[_grade(55)] * 9, store=store)
    await execute_run(Workbench(store, files, llm, capturer, SETTINGS), SCOPE, run.id)
    saved, done = await _job(store, run.id)
    results = await store.scorecard_evaluations.for_run(SCOPE, run.id)
    assert done.state == JobState.done
    assert saved.scorecard_revision_ids == [general.id, based_on_personas.id]
    assert [(e.scorecard_revision_id, e.evidence_id, e.score) for e in results] == [
        (general.id, saved.evidence_id, 72),
        (based_on_personas.id, saved.evidence_id, 55),
    ]
    assert capturer.asked == [(run.url, run.viewport)]
    assert "Head of Product" not in str(seen) and "Event tracking breaks" not in str(seen)


async def test_retry_uses_the_saved_capture_and_card_evaluation(store: Store, files: LocalFileStore, project: Project):
    """A resumed job only grades the outstanding card."""
    run_id = await _started(store, project)
    capture = await take_capture(store, files, SCOPE, FakeCapturer(), url="https://acme.example", viewport=Viewport.desktop)
    await store.score_runs.update(SCOPE, run_id, RunPatch(evidence_id=capture.id))
    await store.scorecard_evaluations.insert(SCOPE, evaluation(run_id=run_id, evidence_id=capture.id))
    unused = FakeCapturer()
    llm, seen = replying(*[_grade(75)] * 9, store=store)
    await execute_run(Workbench(store, files, llm, unused, SETTINGS), SCOPE, run_id)
    run, done = await _job(store, run_id)
    assert done.state == JobState.done
    assert unused.asked == [] and len(seen) == 9
    assert [item.score for item in run.cards] == [50, 75]


async def test_existing_card_keeps_working_after_its_source_committee_is_deleted(
    store: Store, project: Project, files: LocalFileStore
):
    """Removing a source group cannot invalidate a finished rubric."""
    await _two_personas(store)
    await store.committees.insert(SCOPE, committee("com_readiness"))
    card = await _card(store, ScorecardAuthoringSource(kind=ScorecardSourceKind.committee, committee_id="com_readiness"))
    await store.committees.delete(SCOPE, "com_readiness")
    run, _ = await start_run(store, SETTINGS, project, USER_ID, None, scorecard_revision_ids=[card.id])
    llm, _ = replying(*[_grade(70)] * 9, store=store)
    await execute_run(Workbench(store, files, llm, FakeCapturer(), SETTINGS), SCOPE, run.id)
    saved, done = await _job(store, run.id)
    assert done.state == JobState.done and saved.cards[0].score == 70


async def test_a_selection_rejects_duplicates_stale_archived_and_foreign_revisions(store: Store, project: Project):
    """Only distinct current unarchived cards of this project can be scored."""
    first = await _card(store, ScorecardAuthoringSource())
    current = await store.scorecards.revise(SCOPE, first, first.content())
    assert current is not None
    with pytest.raises(RunRefusedError, match="only once"):
        await start_run(store, SETTINGS, project, USER_ID, None, scorecard_revision_ids=[current.id, current.id])
    with pytest.raises(RunRefusedError, match="newer revision"):
        await start_run(store, SETTINGS, project, USER_ID, None, scorecard_revision_ids=[first.id])
    sibling = Project(id="proj_sibling", workspace_id=WORKSPACE_ID, name="Sibling", created_by=USER_ID)
    await store.projects.insert(sibling.scope.workspace, sibling)
    foreign = scorecard("card_foreign", project_id=sibling.id)
    await store.scorecards.insert(sibling.scope, foreign)
    with pytest.raises(RunRefusedError, match="unavailable"):
        await start_run(store, SETTINGS, project, USER_ID, None, scorecard_revision_ids=[foreign.id])
    archived = await store.scorecards.set_archived(SCOPE, current.scorecard_id, True)
    assert archived is not None
    with pytest.raises(RunRefusedError, match="unavailable"):
        await start_run(store, SETTINGS, project, USER_ID, None, scorecard_revision_ids=[current.id])


@pytest.mark.parametrize(
    ("provider", "status", "should_retry"),
    [
        ("vertex", 429, True),
        ("vertex", 403, False),
        ("openai", 503, True),
        ("openai", 401, False),
        ("openai", 0, True),
    ],
)
async def test_batch_capacity_and_connection_failures_keep_the_hold_until_recovery(
    store,
    files,
    project,
    provider,
    status,
    should_retry,
):
    """The next sweep can resume transient failures. A permanent refusal promptly releases the hold."""
    import httpx2
    from google.genai.errors import APIError
    from openai import APIConnectionError, APIStatusError

    run_id = await _started(store, project)
    mock = AsyncMock()
    request = httpx2.Request("GET", "https://api.openai.com/v1/batches/fixture")
    if provider == "vertex":
        error = APIError(status, {"error": {"message": "provider refused"}})
    elif status:
        error = APIStatusError("provider refused", response=httpx2.Response(status, request=request), body={})
    else:
        error = APIConnectionError(request=request)
    mock.ready.side_effect = error
    bench = Workbench(store, files, replying()[0], FakeCapturer(), SETTINGS, mock)
    await execute_run(bench, SCOPE, run_id)
    _, found = await _job(store, run_id)
    assert found.active == should_retry
    assert found.stage == "Waiting for batch capacity" if should_retry else found.error == OUTAGE
    assert (await store.wallet.open(SCOPE.workspace)).balance == (6 if should_retry else 8)


async def test_sweeper_requeues_each_waiting_run_only_once_per_minute(store, project, queue, monkeypatch):
    """A lost delivery resumes in its originating project without duplicating work on a repeated sweep."""
    run_id = await _started(store, project, BATCHED)
    monkeypatch.setattr(runs, "Store", lambda: store)
    fixed = now()
    monkeypatch.setattr(runs, "now", lambda: fixed)
    await runs.resume_grading_batches()
    await runs.resume_grading_batches()
    assert [task.payload["run_id"] for task in queue.named(TASK)] == [run_id, run_id]


async def test_a_local_capture_is_pinned_before_worker_dispatch(store, project, files, queue):
    """Starting from trusted local evidence queues the ordinary billed run with that project capture."""
    await _two_cards(store)
    saved = await take_capture(store, files, SCOPE, FakeCapturer(captured()), url="Pricing PDF", viewport=Viewport.phone)
    run, job = await start_run(store, SETTINGS, project, USER_ID, None, capture=saved, scorecard_revision_ids=["card_1"])
    assert (run.evidence_id, run.url, run.viewport) == (saved.id, saved.url, Viewport.phone)
    assert job.active and queue.named(TASK)


async def test_worker_fails_a_run_if_its_pinned_evidence_was_removed(store, project, files):
    await _two_cards(store)
    saved = await take_capture(store, files, SCOPE, FakeCapturer(captured()), url="Local PDF", viewport=Viewport.desktop)
    run, _ = await start_run(store, SETTINGS, project, USER_ID, None, capture=saved, scorecard_revision_ids=["card_1"])
    assert await store.scoring_evidence.delete(SCOPE, saved.id)
    capturer = FakeCapturer()
    await execute_run(Workbench(store, files, unreachable(), capturer, SETTINGS), SCOPE, run.id)
    _, failed = await _job(store, run.id)
    assert failed.state == JobState.failed
    assert failed.error == "The capture pinned to this run was removed."
    assert not capturer.asked


async def test_cli_cannot_score_another_projects_pinned_capture(store, project, queue):
    from personascore.general.backend.store.store_testing import capture

    with pytest.raises(RunRefusedError, match="from this project"):
        await start_run(
            store, SETTINGS, project, USER_ID, None, capture=capture(project_id="proj_else"), scorecard_revision_ids=[]
        )
    assert not queue.named(TASK)


async def test_prepared_document_is_graded_without_recapturing_its_source(store, files, project):
    from personascore.general.backend.store.documents import Document
    from personascore.general.backend.store.store_testing import capture
    from personascore.sites.backend.document_intake import evidence_id_for_document

    await _two_cards(store)
    document_id = "doc_1234567890abcdef"
    await store.documents.insert(
        SCOPE,
        Document(
            id=document_id,
            workspace_id=SCOPE.workspace_id,
            project_id=SCOPE.project_id,
            filename="Pricing.docx",
            size=22,
            sha256="0" * 64,
            state="ready",
        ),
    )
    draft = capture(
        evidence_id_for_document(document_id),
        document_id=document_id,
        url=None,
        final_url=None,
        viewport=None,
        pdf_path="evidence",
        cover_path="cover",
    )
    await store.scoring_evidence.insert(SCOPE, draft)
    await files.put_bytes("evidence", b"%PDF prepared document")
    run, _ = await start_run(
        store, SETTINGS, project, USER_ID, None, document_id=document_id, scorecard_revision_ids=["card_1"]
    )
    llm, seen = replying(*[_grade(60)] * 9, store=store)
    browser = FakeCapturer(error=AssertionError("A native document must not navigate"))
    await execute_run(Workbench(store, files, llm, browser, SETTINGS), SCOPE, run.id)
    assert not browser.asked and seen
    (prompt,) = [part for part in seen[0][-1].parts if isinstance(part, UserPromptPart)]
    assert isinstance(prompt.content[1], BinaryContent) and prompt.content[1].data == b"%PDF prepared document"
    assert (await _job(store, run.id))[1].state == JobState.done


async def test_busy_and_unprepared_documents_cannot_reserve_a_scoring_run(store, project):
    document_id = "doc_1234567890abcdef"

    async def submit():
        await start_run(store, SETTINGS, project, USER_ID, None, document_id=document_id, scorecard_revision_ids=["card_1"])

    async with store.leases.hold(f"document:{document_id}") as held:
        assert held
        with pytest.raises(RunRefusedError, match="busy"):
            await submit()
    with pytest.raises(RunRefusedError, match="Prepare the document"):
        await submit()
    assert await store.score_runs.count(SCOPE) == 0 and await store.jobs.count(SCOPE) == 0


@pytest.mark.parametrize(
    ("settings", "address", "secret"),
    [
        (
            Settings(runtime_environment="cloud", capture_origin="https://capture-test.run.app"),
            "https://capture-test.run.app",
            None,
        ),
        (
            Settings(
                runtime_environment="cloud",
                capture_private_origin="https://private-capture.example",
                capture_shared_secret="test-capture-secret",
            ),
            "https://private-capture.example",
            "test-capture-secret",
        ),
        (Settings(runtime_environment="cloud"), None, None),
    ],
)
async def test_cloud_scoring_dispatches_only_through_isolated_capture(
    store: Store, files: LocalFileStore, monkeypatch: pytest.MonkeyPatch, settings: Settings, address, secret
):
    run = await store.score_runs.insert(SCOPE, score_run())
    llm, _ = replying(store=store)
    execute = AsyncMock()
    capturer = FakeCapturer()
    remote = []

    def build(origin, *, shared_secret=None):
        remote.append((origin, shared_secret))
        return capturer

    monkeypatch.setattr(runs, "Store", lambda: store)
    monkeypatch.setattr(runs, "get_settings", lambda: settings)
    monkeypatch.setattr(runs, "get_files", lambda: files)
    monkeypatch.setattr(runs, "LlmRun", lambda *_args, **_kwargs: llm)
    monkeypatch.setattr(runs, "RemoteCapturer", build)
    monkeypatch.setattr(runs, "execute_run", execute)
    if address:
        await score_run_task(SCOPE.workspace_id, SCOPE.project_id, run.id)
        assert remote == [(address, secret)]
        execute.assert_awaited_once_with(Workbench(store, files, llm, capturer, settings), SCOPE, run.id)
    else:
        with pytest.raises(RuntimeError, match="require an isolated capture service"):
            await score_run_task(SCOPE.workspace_id, SCOPE.project_id, run.id)
        assert remote == []
        execute.assert_not_awaited()
    assert llm.closed


async def test_a_document_run_refuses_a_second_web_input_before_preparation(store: Store, project: Project):
    with pytest.raises(RunRefusedError, match="Choose either a document or a web page"):
        await start_run(
            store,
            SETTINGS,
            project,
            USER_ID,
            "https://acme.example",
            document_id="doc_1234567890abcdef",
            scorecard_revision_ids=["card_1"],
        )
    assert await store.score_runs.count(SCOPE) == 0 and await store.jobs.count(SCOPE) == 0
