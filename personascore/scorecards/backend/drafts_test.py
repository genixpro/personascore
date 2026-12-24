"""Proposing a described scorecard's questions: what code keeps of the model's answer, starting, and what is stored.

The model is a double that returns a scripted proposal, so nothing here reaches a model.
"""

from __future__ import annotations

import json

import pytest

from personascore.conftest import PROJECT_ID, USER_ID, WORKSPACE_ID
from personascore.general.backend import work
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.llm_testing import decimal_fields, replying
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.scorecards import (
    CALIBRATED_SCORES,
    CalibrationAttempt,
    CardContent,
    ScorecardAuthoringSource,
)
from personascore.general.backend.store.store_testing import SCOPE, claim, committee, persona, research
from personascore.general.backend.work.jobs import JobRefusedError
from personascore.ontology.backend.enums import ClaimKind, JobKind, JobState, ResearchModule, ScorecardSourceKind
from personascore.ontology.backend.psychographics import PsychographicObservation
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.personas.backend.personas import add_persona
from personascore.personas.backend.research import Workbench, execute_research, start_research
from personascore.personas.backend.research_testing import LINK, answer, locate, provider_response, researching
from personascore.personas.backend.schemas import PersonaCreate
from personascore.scorecards.backend import drafts
from personascore.scorecards.backend.drafts import (
    MOST,
    NOTHING,
    PROJECT_GONE,
    TASK,
    DraftRequest,
    ProposedAnchor,
    ProposedCard,
    ProposedCriterion,
    execute_draft,
    kept_criteria,
    prompt_for,
    start_draft,
)
from personascore.scorecards.backend.grading import Finding, Grade, grade
from personascore.sites.backend.capture_testing import FAKE_PDF

SETTINGS = Settings()
REQUEST = DraftRequest(
    request_id="req-1",
    name="Pricing page",
    description="Can a buyer tell what it costs and what they get?",
    authoring_source=ScorecardAuthoringSource(kind=ScorecardSourceKind.none),
)


def _anchors(*scores: int) -> list[ProposedAnchor]:
    return [ProposedAnchor(score=s, text=f"At {s}.") for s in scores]


def _criterion(title: str, weight: int = 1, **fields: object) -> ProposedCriterion:
    base: dict[str, object] = {"title": title, "weight": weight, "anchors": _anchors(*CALIBRATED_SCORES)}
    return ProposedCriterion.model_validate(base | fields)


PROPOSED = ProposedCard(
    criteria=[
        _criterion("Upfront pricing", 3, id="price_upfront"),
        _criterion("Plan inclusions", 1),
    ]
)


@pytest.mark.unit
def test_the_model_is_asked_for_whole_numbers_only():
    """Gemini wrote a decimal weight's digits until the answer hit its token limit (production, 2026-12-09)."""
    assert decimal_fields(ProposedCard) == []


@pytest.mark.unit
def test_the_model_must_give_every_question_its_anchors():
    """Gemini leaves out a field the schema lets it skip, and a title without anchors cannot be kept."""
    criterion = ProposedCard.model_json_schema()["$defs"]["ProposedCriterion"]
    assert {"title", "anchors"} <= set(criterion["required"])
    assert set(ProposedCard.model_json_schema()["$defs"]["ProposedAnchor"]["required"]) == {"score", "text"}


@pytest.mark.unit
def test_questions_get_plain_distinct_ids_and_weights_become_whole_shares():
    kept = kept_criteria(
        [
            _criterion("Upfront pricing", 3, id="Price Upfront!"),
            _criterion("Upfront pricing", 1, id="price_upfront"),
            _criterion("  What is   included?  ", 0),
        ],
        avoid=[],
    )
    assert [c.id for c in kept] == ["price_upfront", "price_upfront_2", "what_is_included"]
    assert [c.title for c in kept][2] == "What is included?"
    # 3 : 1 : 1 (a weight that is not positive counts as 1), in whole shares of 100.
    assert [c.weight for c in kept] == [60, 20, 20]


@pytest.mark.unit
def test_anchors_are_put_in_order_each_score_once_and_a_question_needs_two():
    jumbled = _criterion("Clear?", anchors=[*_anchors(100, 0, 50), ProposedAnchor(score=50, text="Again."), *_anchors(140)])
    blank = _criterion("Blank?", anchors=[ProposedAnchor(score=0, text=" "), *_anchors(100)])
    (clear,) = kept_criteria([jumbled, blank, _criterion("   ")], avoid=[])
    assert [a.score for a in clear.anchors] == [0, 50, 100]
    assert clear.anchors[1].text == "At 50."


@pytest.mark.unit
def test_a_question_naming_the_product_is_dropped_and_no_more_than_the_most_are_kept():
    named = _criterion("Does Acme look trustworthy?")
    in_anchor = _criterion("Trustworthy?", anchors=[ProposedAnchor(score=0, text="Acme hides it."), *_anchors(100)])
    many = [_criterion(f"Question {n}?") for n in range(MOST + 3)]
    kept = kept_criteria([named, in_anchor, *many], avoid=["Acme"])
    assert len(kept) == MOST
    assert all("acme" not in c.title.casefold() for c in kept)


@pytest.mark.unit
def test_the_prompt_gives_the_description_and_judges_as_data_and_research_findings_only():
    found = research()
    who = persona("per_1", name="Head of Product")
    chosen = REQUEST.model_copy(
        update={"authoring_source": ScorecardAuthoringSource(kind=ScorecardSourceKind.personas, persona_ids=["per_1"])}
    )
    told = prompt_for(chosen, product_description="Analytics for product teams.", sources=[(who, found, 3)])
    assert "Can a buyer tell what it costs" in told and "Analytics for product teams." in told
    assert "Head of Product" in told and "Owns the roadmap and answers for adoption." in told
    assert '"authoring_weight": 3' in told
    assert "Setup will eat a sprint." not in told, "a hypothesis is not a finding"
    nobody = prompt_for(REQUEST, product_description="", sources=[])
    assert '"authoring_sources": []' in nobody


@pytest.mark.unit
def test_the_prompt_gives_psychographic_findings_and_published_figures_together():
    asked = [ResearchModule.role, ResearchModule.psychographics]
    figure = PsychographicObservation.model_validate(
        {
            "data": {
                "dimension": "attitude",
                "trait": "trust the accuracy of AI tools",
                "kind": "share",
                "value": 41,
                "population": "Product managers",
                "geography": "United States",
                "year": 2025,
                "coverage": "target",
            },
            "source_ids": ["src_1"],
        }
    )
    found = research(
        researched_modules=asked,
        claims=[
            claim(kind=ClaimKind.psychographic, statement="They trust a peer over any vendor."),
            claim("claim_2", kind=ClaimKind.psychographic, statement="They fear blame most.", source_ids=[]),
        ],
        psychographics=[figure],
    )
    who = persona("per_1", research_modules=asked)
    chosen = REQUEST.model_copy(
        update={"authoring_source": ScorecardAuthoringSource(kind=ScorecardSourceKind.personas, persona_ids=["per_1"])}
    )
    told = prompt_for(chosen, product_description="", sources=[(who, found, 3)])
    assert "They trust a peer over any vendor." in told
    assert "They fear blame most." not in told, "a hypothesis is not a finding"
    assert "trust the accuracy of AI tools" in told and '"share"' in told
    assert "src_1" not in told


@pytest.mark.record_store
@pytest.mark.component
async def test_a_draft_is_queued_once_per_wizard_draft(store: Store, project: Project, queue: work.MemoryQueue):
    started = await start_draft(store, SETTINGS, project, USER_ID, REQUEST)
    assert (started.kind, started.target_id, started.state) == (JobKind.scorecard_draft, "req-1", JobState.queued)
    (queued,) = queue.named(TASK)
    assert queued.payload["workspace_id"] == WORKSPACE_ID and queued.payload["project_id"] == PROJECT_ID
    assert json.loads(queued.payload["request"]) == REQUEST.model_dump(mode="json")
    with pytest.raises(JobRefusedError, match="already running"):
        await start_draft(store, SETTINGS, project, USER_ID, REQUEST)
    with pytest.raises(JobRefusedError, match="1 times"):
        await start_draft(
            store,
            Settings(max_scorecard_drafts_per_day=1),
            project,
            USER_ID,
            REQUEST.model_copy(update={"request_id": "req-2"}),
        )


@pytest.fixture
def assessments(monkeypatch: pytest.MonkeyPatch):
    """Script the quality response while preserving the real draft validation and job writes."""
    scores = [80]

    async def assess(llm, model, criteria, context, number, *, cache):
        return CalibrationAttempt(round=number, score=scores[min(number - 1, len(scores) - 1)])

    monkeypatch.setattr(drafts, "assess", assess)
    return scores


@pytest.mark.record_store
@pytest.mark.component
async def test_a_draft_stores_the_checked_questions_for_its_job(
    store: Store, project: Project, queue: work.MemoryQueue, assessments
):
    await store.personas.insert(SCOPE, persona("per_1"))
    asking = REQUEST.model_copy(
        update={"authoring_source": ScorecardAuthoringSource(kind=ScorecardSourceKind.personas, persona_ids=["per_1"])}
    )
    started = await start_draft(store, SETTINGS, project, USER_ID, asking)
    llm, seen = replying(PROPOSED, store=store)
    await execute_draft(store, llm, SETTINGS, SCOPE, started.id, request=asking)
    done = await store.jobs.get(SCOPE, started.id)
    assert done is not None and done.state == JobState.done
    draft = await store.scorecard_drafts.for_job(SCOPE, started.id)
    assert draft is not None and [c.id for c in draft.criteria] == ["price_upfront", "plan_inclusions"]
    assert draft.request_id == "req-1"
    assert draft.calibration is not None and draft.calibration.outcome == "passed"
    assert len(draft.calibration.attempts) == 1
    assert "Head of Product" in str(seen[0])


@pytest.mark.record_store
@pytest.mark.integration
async def test_first_time_stroller_shopper_drives_research_and_scoring(
    store: Store, project: Project, queue: work.MemoryQueue, assessments
):
    updated = await store.projects.set_product(
        WorkspaceScope(workspace_id=project.workspace_id),
        project.id,
        project.product.model_copy(update={"description": "Baby strollers"}),
    )
    assert updated is not None
    project = updated
    shopper = await add_persona(
        store,
        SETTINGS,
        SCOPE,
        USER_ID,
        PersonaCreate.model_validate(
            {
                "name": "First-time stroller shopper",
                "purchase_context": "consumer",
                "segment": "Parents shopping for their first stroller",
                "description": "Needs a folded stroller to fit in a small car boot.",
            }
        ),
    )
    concern = "Shoppers hesitate when they cannot compare folded dimensions with the room in their car."
    reply = provider_response(answer(pains=[concern]), {concern: [f"{LINK}thread"]}, titles={f"{LINK}thread": "reddit.com"})
    research_llm, searches = researching(reply, store)
    research_job = await start_research(store, SETTINGS, shopper, USER_ID)
    await execute_research(Workbench(store, research_llm, SETTINGS, locate), SCOPE, research_job.id)
    assert "personal or household purchase" in str(searches[0])
    assert "Parents shopping for their first stroller" in str(searches[0])
    report = await store.research.latest_for(SCOPE, shopper.id)
    assert report is not None and concern in [finding.statement for finding in report.findings]

    request = REQUEST.model_copy(
        update={
            "name": "Stroller product page",
            "description": "Help a first-time shopper decide whether the stroller fits.",
            "authoring_source": ScorecardAuthoringSource(kind=ScorecardSourceKind.personas, persona_ids=[shopper.id]),
        }
    )
    rubric = ProposedCard(criteria=[_criterion("Folded stroller dimensions", id="folded_dimensions")])
    draft_llm, authored = replying(rubric, store=store)
    draft_job = await start_draft(store, SETTINGS, project, USER_ID, request)
    await execute_draft(store, draft_llm, SETTINGS, SCOPE, draft_job.id, request=request)
    assert '"purchase_context": "consumer"' in str(authored[0])
    assert concern in str(authored[0])
    draft = await store.scorecard_drafts.for_job(SCOPE, draft_job.id)
    assert draft is not None
    card = CardContent(name=request.name, criteria=draft.criteria)

    response = Grade(
        findings=[
            Finding(
                criterion="folded_dimensions",
                score=60,
                page=1,
                evidence="Folded dimensions are listed.",
                improvement="Show how the folded stroller fits in a compact car.",
            )
        ]
    )
    judge_llm, judged = replying(response, store=store)
    _, totals = await grade(judge_llm, SETTINGS.model_copy(update={"grade_repeats": 1}), card, pdf=FAKE_PDF, pages=1)
    assert totals == [60]
    assert "Folded stroller dimensions" in str(judged[0])


@pytest.mark.record_store
@pytest.mark.component
async def test_a_draft_with_nothing_usable_fails_with_a_plain_reason(
    store: Store, project: Project, queue: work.MemoryQueue
):
    started = await start_draft(store, SETTINGS, project, USER_ID, REQUEST)
    llm, _ = replying(*[ProposedCard(criteria=[_criterion("Is Acme good?")])] * 10, store=store)
    await execute_draft(store, llm, SETTINGS, SCOPE, started.id, request=REQUEST)
    failed = await store.jobs.get(SCOPE, started.id)
    assert failed is not None and (failed.state, failed.error) == (JobState.failed, NOTHING)
    draft = await store.scorecard_drafts.for_job(SCOPE, started.id)
    assert draft is not None and draft.calibration is not None and draft.calibration.outcome == "unusable"
    assert len(draft.calibration.attempts) == 10


@pytest.mark.record_store
@pytest.mark.component
async def test_the_queued_task_runs_the_draft_under_a_lease(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch, assessments
):
    started = await start_draft(store, SETTINGS, project, USER_ID, REQUEST)
    llm, seen = replying(PROPOSED, store=store)
    made: list[dict[str, object]] = []

    def llm_for(*args: object, **kwargs: object) -> LlmRun:
        made.append(kwargs)
        return llm

    # The task builds its own store, settings and model; each is swapped for the test's.
    monkeypatch.setattr(drafts, "Store", lambda: store)
    monkeypatch.setattr(drafts, "get_settings", lambda: SETTINGS)
    monkeypatch.setattr(drafts, "LlmRun", llm_for)
    async with store.leases.hold(f"scorecard_draft:{started.id}"):
        # Another worker holds the job: this delivery is a duplicate and does nothing.
        await drafts.draft_task(WORKSPACE_ID, PROJECT_ID, started.id, REQUEST.model_dump_json())
    assert seen == []
    assert await queue.run() == 1
    done = await store.jobs.get(SCOPE, started.id)
    assert done is not None and done.state == JobState.done
    assert llm.closed, "the model's connections are closed when the task ends"
    assert made == [{"workspace_id": WORKSPACE_ID, "project_id": PROJECT_ID, "job_id": started.id}]


@pytest.mark.record_store
@pytest.mark.component
async def test_a_draft_for_a_removed_project_fails_without_asking_the_model(
    store: Store, project: Project, queue: work.MemoryQueue
):
    started = await start_draft(store, SETTINGS, project, USER_ID, REQUEST)
    await store.db["projects"].delete_one({"_id": project.id})
    llm, seen = replying(PROPOSED, store=store)
    await execute_draft(store, llm, SETTINGS, SCOPE, started.id, request=REQUEST)
    failed = await store.jobs.get(SCOPE, started.id)
    assert failed is not None and (failed.state, failed.error) == (JobState.failed, PROJECT_GONE)
    assert seen == []


@pytest.mark.record_store
@pytest.mark.component
async def test_a_draft_for_a_removed_committee_fails_before_grading(store: Store, project: Project, queue: work.MemoryQueue):
    await store.committees.insert(SCOPE, committee())
    requested = REQUEST.model_copy(
        update={"authoring_source": ScorecardAuthoringSource(kind=ScorecardSourceKind.committee, committee_id="com_1")}
    )
    started = await start_draft(store, SETTINGS, project, USER_ID, requested)
    await store.committees.delete(SCOPE, "com_1")
    llm, seen = replying(store=store)
    await execute_draft(store, llm, SETTINGS, SCOPE, started.id, request=requested)
    failed = await store.jobs.get(SCOPE, started.id)
    assert failed is not None and (failed.state, failed.error) == (
        JobState.failed,
        "The chosen committee is not in this project.",
    )
    assert await store.scorecard_drafts.for_job(SCOPE, started.id) is None
    assert seen == []


@pytest.mark.record_store
@pytest.mark.component
async def test_tenth_complete_round_is_delivered_privately_as_fallback(
    store: Store, project: Project, queue: work.MemoryQueue, assessments
):
    """An under-80 scorecard still completes the job successfully after the last repair."""
    assessments[:] = [60]
    started = await start_draft(store, SETTINGS, project, USER_ID, REQUEST)
    candidates = [ProposedCard(criteria=[_criterion(f"Pricing example {n}", id="price")]) for n in range(1, 11)]
    llm, seen = replying(*candidates, store=store)
    await execute_draft(store, llm, SETTINGS, SCOPE, started.id, request=REQUEST)
    saved = await store.scorecard_drafts.for_job(SCOPE, started.id)
    job = await store.jobs.get(SCOPE, started.id)
    assert len(seen) == 10 and saved is not None and job is not None
    assert job.state == JobState.done
    assert saved.calibration is not None and saved.calibration.outcome == "fallback"
    assert saved.calibration.delivered_round == 10
    assert saved.criteria[0].title == "Pricing example 10"


@pytest.mark.record_store
@pytest.mark.component
async def test_missing_regeneration_base_does_not_ask_the_model(store, project, queue):
    """A queued regeneration can only use a revision from its own project."""
    asking = REQUEST.model_copy(update={"base_scorecard_revision_id": "card_missing"})
    started = await start_draft(store, SETTINGS, project, USER_ID, asking)
    llm, seen = replying(PROPOSED, store=store)
    await execute_draft(store, llm, SETTINGS, SCOPE, started.id, request=asking)
    job = await store.jobs.get(SCOPE, started.id)
    assert job is not None and job.state == JobState.failed and not seen


@pytest.mark.record_store
@pytest.mark.component
async def test_final_structural_failure_uses_previous_complete_round(store, project, queue, monkeypatch):
    """An incomplete repair cannot replace a complete, lower-quality rubric."""
    started = await start_draft(store, SETTINGS, project, USER_ID, REQUEST)
    complete = ProposedCard(criteria=[_criterion("Price visibility", id="price")])
    incomplete = ProposedCard(criteria=[_criterion("Incomplete?", id="price", anchors=_anchors(0, 100))])
    llm, _ = replying(*([complete] * 9 + [incomplete]), store=store)

    async def assess(llm, model, criteria, context, number, *, cache):
        if number == 8:
            raise TimeoutError
        return CalibrationAttempt(round=number, score=70, issues=["A similarity check failed."])

    monkeypatch.setattr(drafts, "assess", assess)
    await execute_draft(store, llm, SETTINGS, SCOPE, started.id, request=REQUEST)
    saved = await store.scorecard_drafts.for_job(SCOPE, started.id)
    assert saved is not None and saved.calibration is not None
    assert saved.calibration.outcome == "fallback"
    assert saved.calibration.delivered_round == 9
    assert saved.criteria[0].title == "Price visibility"
    assert saved.calibration.attempts[9].issues


@pytest.mark.component
@pytest.mark.record_store
async def test_self_hosted_calibration_requires_an_embedding_provider_before_queueing(store: Store, project: Project):
    settings = Settings(deployment_preset="local", model_embedding="anthropic:text-only")
    with pytest.raises(JobRefusedError, match="MODEL_EMBEDDING"):
        await start_draft(store, settings, project, USER_ID, REQUEST)
    assert await store.jobs.count(project.scope) == 0
