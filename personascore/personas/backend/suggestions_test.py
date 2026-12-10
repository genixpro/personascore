"""Suggesting personas: which of the model's suggestions are kept, when a run may start, and what it stores.

The model is a double that returns scripted suggestions, so nothing here reaches a model.
"""

from __future__ import annotations

import pytest
from pydantic_ai.messages import ModelRequest, UserPromptPart

from personascore.conftest import PROJECT_ID, USER_ID, WORKSPACE_ID
from personascore.general.backend import work
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.llm_testing import replying
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Product, Project
from personascore.general.backend.store.store_testing import SCOPE, persona
from personascore.general.backend.work.jobs import JobRefusedError
from personascore.ontology.backend.enums import BuyingRole, JobKind, JobState
from personascore.personas.backend import suggestions
from personascore.personas.backend.schemas import NAME_MAX
from personascore.personas.backend.suggestions import (
    MOST,
    NO_BRIEF,
    NOTHING,
    TASK,
    Proposed,
    ProposedPersona,
    execute_suggestions,
    kept,
    prompt_for,
    start_suggestions,
    suggestions_task,
)

SETTINGS = Settings()


def _candidate(name: str, **fields: object) -> ProposedPersona:
    base = {"segment": "B2B software, 20 to 80 people", "buying_role": BuyingRole.evaluator, "weight": 3}
    return ProposedPersona.model_validate({"name": name} | base | fields)


PROPOSED = Proposed(
    suggestions=[
        _candidate("Head of Product", description="Owns the roadmap.", reason="Chooses the tool."),
        _candidate("Founder and CEO", buying_role=BuyingRole.budget_owner, weight=4),
        _candidate("Lead Engineer", buying_role=BuyingRole.gatekeeper, weight=2),
    ]
)


@pytest.mark.unit
def test_only_named_new_candidates_are_kept_each_once_and_no_more_than_the_most():
    proposed = [
        _candidate("  Head of   Product "),
        _candidate("head of product"),
        _candidate("   "),
        _candidate("Founder and CEO"),
        *[_candidate(f"Role {n}") for n in range(MOST + 2)],
    ]
    found = kept(proposed, listed=["founder and ceo "])
    # The same role twice, a blank name and a persona the project already has are all dropped.
    assert [c.name for c in found] == ["Head of Product", *[f"Role {n}" for n in range(MOST - 1)]]
    assert [c.id for c in found] == [f"suggestion_{n}" for n in range(1, MOST + 1)]


@pytest.mark.unit
def test_a_candidate_s_fields_are_pulled_into_what_a_persona_may_hold():
    (found,) = kept([_candidate("N" * (NAME_MAX + 10), weight=9, reason=" Decides \n the purchase. ")], listed=[])
    assert (len(found.name), found.weight, found.reason) == (NAME_MAX, 4, "Decides the purchase.")
    (low,) = kept([_candidate("CTO", weight=-3)], listed=[])
    assert low.weight == 0


@pytest.mark.record_store
@pytest.mark.component
async def test_the_prompt_describes_the_product_and_who_is_listed_but_never_names_the_product(project: Project):
    described = project.model_copy(
        update={
            "product": Product(
                url="https://acme.example",
                description="Shows teams what accounts use.",
                category="product analytics",
                alternatives=["Mixpanel"],
            )
        }
    )
    text = prompt_for(described, ["Head of Product"])
    for expected in ("Shows teams what accounts use.", "product analytics", "Mixpanel", "Head of Product"):
        assert expected in text
    assert "acme.example" not in text and "Acme onboarding" not in text
    assert '"already_listed": "nobody yet"' in prompt_for(described, [])


# ---------------------------------------------------------------------------- starting


@pytest.mark.record_store
@pytest.mark.component
async def test_starting_a_run_queues_it_and_one_runs_at_a_time(store: Store, project: Project, queue: work.MemoryQueue):
    started = await start_suggestions(store, SETTINGS, project, USER_ID)
    assert (started.kind, started.target_id, started.state) == (JobKind.persona_suggestions, PROJECT_ID, JobState.queued)
    (queued,) = queue.named(TASK)
    assert queued.payload == {"workspace_id": WORKSPACE_ID, "project_id": PROJECT_ID, "job_id": started.id}
    with pytest.raises(JobRefusedError, match="already running"):
        await start_suggestions(store, SETTINGS, project, USER_ID)


@pytest.mark.record_store
@pytest.mark.component
async def test_a_product_with_no_description_or_a_spent_cap_refuses_the_run(
    store: Store, project: Project, queue: work.MemoryQueue
):
    blank = project.model_copy(update={"product": Product(url="https://acme.example", description="  ")})
    with pytest.raises(JobRefusedError, match=NO_BRIEF):
        await start_suggestions(store, SETTINGS, blank, USER_ID)
    with pytest.raises(JobRefusedError, match="the most it can"):
        await start_suggestions(store, Settings(max_persona_suggestion_runs_per_day=0), project, USER_ID)
    assert queue.named(TASK) == []


# ---------------------------------------------------------------------------- running


@pytest.mark.record_store
@pytest.mark.component
async def test_a_run_stores_the_candidates_and_adds_no_persona(store: Store, project: Project):
    await store.personas.insert(SCOPE, persona("per_1", name="Founder and CEO"))
    started = await start_suggestions(store, SETTINGS, project, USER_ID)
    llm, seen = replying(PROPOSED, store=store)
    await execute_suggestions(store, llm, SETTINGS, SCOPE, started.id)

    done = await store.jobs.get(SCOPE, started.id)
    assert done is not None and (done.state, done.done) == (JobState.done, 1)
    stored = await store.persona_suggestion_sets.latest(SCOPE)
    assert stored is not None and (stored.job_id, stored.created_by) == (started.id, USER_ID)
    # The persona the project already has is not suggested again.
    assert [(c.id, c.name, c.buying_role, c.weight) for c in stored.suggestions] == [
        ("suggestion_1", "Head of Product", BuyingRole.evaluator, 3),
        ("suggestion_2", "Lead Engineer", BuyingRole.gatekeeper, 2),
    ]
    assert (stored.suggestions[0].description, stored.suggestions[0].reason) == ("Owns the roadmap.", "Chooses the tool.")
    # A suggestion is the user's to add.
    assert await store.personas.count(SCOPE) == 1
    prompt = next(
        p.content for m in seen[0] if isinstance(m, ModelRequest) for p in m.parts if isinstance(p, UserPromptPart)
    )
    assert "Founder and CEO" in str(prompt), "the model is told who is already listed"


@pytest.mark.record_store
@pytest.mark.component
async def test_a_run_that_suggests_nobody_new_fails_and_stores_nothing(store: Store, project: Project):
    await store.personas.insert(SCOPE, persona("per_1", name="CTO"))
    started = await start_suggestions(store, SETTINGS, project, USER_ID)
    llm, _ = replying(Proposed(suggestions=[_candidate("CTO"), _candidate(" ")]), store=store)
    await execute_suggestions(store, llm, SETTINGS, SCOPE, started.id)
    failed = await store.jobs.get(SCOPE, started.id)
    assert failed is not None and (failed.state, failed.error) == (JobState.failed, NOTHING)
    assert await store.persona_suggestion_sets.latest(SCOPE) is None


@pytest.mark.record_store
@pytest.mark.component
async def test_the_queued_task_runs_the_job_under_a_lease(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    started = await start_suggestions(store, SETTINGS, project, USER_ID)
    llm, seen = replying(PROPOSED, store=store)
    made: list[dict[str, object]] = []

    def llm_for(*args: object, **kwargs: object) -> LlmRun:
        made.append(kwargs)
        return llm

    # The task builds its own store, settings and model; each is swapped for the test's.
    monkeypatch.setattr(suggestions, "Store", lambda: store)
    monkeypatch.setattr(suggestions, "get_settings", lambda: SETTINGS)
    monkeypatch.setattr(suggestions, "LlmRun", llm_for)

    async with store.leases.hold(f"persona_suggestions:{started.id}"):
        # Another worker holds the job: this delivery is a duplicate and does nothing.
        await suggestions_task(WORKSPACE_ID, PROJECT_ID, started.id)
    assert seen == []

    assert await queue.run() == 1
    done = await store.jobs.get(SCOPE, started.id)
    assert done is not None and done.state == JobState.done
    assert llm.closed, "the model's connections are closed when the task ends"
    assert made == [{"workspace_id": WORKSPACE_ID, "project_id": PROJECT_ID, "job_id": started.id}]
