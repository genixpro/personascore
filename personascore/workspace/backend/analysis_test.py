"""Reading a product's website: what is kept of the model's answer, when a reading may start, and what it stores.

The model is a double that returns a scripted reading, so nothing here opens a site or reaches a model.
"""

from __future__ import annotations

import pytest
from pydantic_ai.messages import ModelRequest, UserPromptPart

from personascore.conftest import PROJECT_ID, USER_ID, WORKSPACE_ID
from personascore.general.backend import work
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.llm_testing import replying, unreachable
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE
from personascore.general.backend.work.jobs import OUTAGE, JobRefusedError
from personascore.ontology.backend.enums import JobKind, JobState
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.workspace.backend import analysis
from personascore.workspace.backend.analysis import (
    NO_ADDRESS,
    PROJECT_GONE,
    TASK,
    UNREADABLE,
    ProductReading,
    analysis_task,
    checked,
    execute_analysis,
    prompt_for,
    read_answer,
    start_analysis,
)
from personascore.workspace.backend.schemas import CATEGORY_MAX, PRODUCT_DESCRIPTION_MAX

SETTINGS = Settings()
SITE = "https://acme.example.com"
READING = ProductReading(
    could_read=True,
    description="Acme shows small product teams which features their accounts use.",
    category="product analytics",
    alternatives=["Mixpanel", "Amplitude"],
)


def _lines(reading: ProductReading) -> str:
    """`reading` as the model is asked to write it."""
    if not reading.could_read:
        return "READ: no"
    listed = ", ".join(reading.alternatives)
    return f"READ: yes\nBRIEF: {reading.description}\nCATEGORY: {reading.category}\nALTERNATIVES: {listed}"


@pytest.mark.unit
def test_the_answer_is_read_line_by_line_whatever_the_model_wraps_its_labels_in():
    text = """Here is what the site says:
READ: Yes
1. **Brief:** Acme shows small product teams which features their accounts use.
- CATEGORY : product analytics
ALTERNATIVES: Mixpanel, Amplitude; PostHog
BRIEF: A second brief is the model repeating itself.
Thanks for asking."""
    assert read_answer(text) == READING.model_copy(update={"alternatives": ["Mixpanel", " Amplitude", " PostHog"]})
    assert read_answer(_lines(READING)).description == READING.description
    # No READ line, or anything but yes, means the site was not read.
    assert read_answer("BRIEF: Probably a tool.").could_read is False
    assert read_answer("READ: no").could_read is False
    assert checked(read_answer("READ: yes\nBRIEF: A tool.\nALTERNATIVES:")) == ProductReading(
        could_read=True, description="A tool."
    )


@pytest.mark.unit
def test_a_reading_is_trimmed_bounded_and_lists_each_alternative_once():
    messy = ProductReading(
        could_read=True,
        description="  Acme shows teams\n what accounts use.  " + "x" * PRODUCT_DESCRIPTION_MAX,
        category=" product   analytics " + "y" * CATEGORY_MAX,
        alternatives=["Mixpanel", " mixpanel ", "", "Amplitude", "PostHog", "Heap", "Pendo", "June"],
    )
    kept = checked(messy)
    assert kept is not None
    assert (
        kept.description.startswith("Acme shows teams what accounts use. x")
        and len(kept.description) == PRODUCT_DESCRIPTION_MAX
    )
    assert kept.category.startswith("product analytics y") and len(kept.category) == CATEGORY_MAX
    assert kept.alternatives == ["Mixpanel", "Amplitude", "PostHog", "Heap", "Pendo"]


@pytest.mark.unit
def test_a_site_that_was_not_read_or_said_nothing_gives_no_proposal():
    # A description written without opening the site is a guess from the address: it is not kept.
    assert checked(READING.model_copy(update={"could_read": False})) is None
    assert checked(ProductReading(could_read=True, description="  ")) is None


@pytest.mark.unit
def test_the_prompt_gives_the_address_and_what_the_user_said_as_data():
    text = prompt_for(SITE, "For small teams.")
    assert '"website": "https://acme.example.com"' in text and '"what_the_user_said": "For small teams."' in text
    assert '"what_the_user_said": "nothing yet"' in prompt_for(SITE, "")


# ---------------------------------------------------------------------------- starting


@pytest.mark.record_store
@pytest.mark.component
async def test_starting_a_reading_queues_it_for_the_address_given_or_the_project_s_own(
    store: Store, project: Project, queue: work.MemoryQueue
):
    started = await start_analysis(store, SETTINGS, project, USER_ID, SITE)
    assert (started.kind, started.target_id, started.total) == (JobKind.product_analysis, PROJECT_ID, 2)
    (queued,) = queue.named(TASK)
    assert queued.payload == {"workspace_id": WORKSPACE_ID, "project_id": PROJECT_ID, "job_id": started.id, "url": SITE}
    assert [e["topics"] for e in await store.events.since(PROJECT_ID, 0, 10)] == [["jobs", "project"]]
    with pytest.raises(JobRefusedError, match="already running"):
        await start_analysis(store, SETTINGS, project, USER_ID, None)


@pytest.mark.record_store
@pytest.mark.component
async def test_a_reading_needs_a_public_address(store: Store, project: Project, queue: work.MemoryQueue):
    nowhere = project.model_copy(update={"product": project.product.model_copy(update={"url": None})})
    for owner, url in ((nowhere, None), (project, "http://localhost:8470/admin"), (project, "http://10.0.0.8/")):
        with pytest.raises(JobRefusedError, match=NO_ADDRESS):
            await start_analysis(store, SETTINGS, owner, USER_ID, url)
    assert queue.named(TASK) == [] and await store.jobs.count(SCOPE) == 0
    # With no address in the request, the project's own website is read.
    await start_analysis(store, SETTINGS, project, USER_ID, None)
    assert queue.named(TASK)[0].payload["url"] == "https://acme.example"


@pytest.mark.record_store
@pytest.mark.component
async def test_the_organization_s_daily_cap_refuses_the_next_reading(store: Store, project: Project):
    capped = Settings(max_product_analyses_per_day=0)
    with pytest.raises(JobRefusedError, match="the most it can"):
        await start_analysis(store, capped, project, USER_ID, SITE)


# ---------------------------------------------------------------------------- running


@pytest.mark.record_store
@pytest.mark.component
async def test_a_reading_stores_its_proposal_and_leaves_the_project_as_it_was(store: Store, project: Project):
    started = await start_analysis(store, SETTINGS, project, USER_ID, SITE)
    llm, seen = replying(_lines(READING), store=store)
    await execute_analysis(store, llm, SETTINGS, SCOPE, started.id, url=SITE)

    done = await store.jobs.get(SCOPE, started.id)
    assert done is not None and (done.state, done.done, done.error) == (JobState.done, 2, None)
    proposal = await store.product_analyses.latest(SCOPE)
    assert proposal is not None
    assert (proposal.url, proposal.description, proposal.category) == (SITE, READING.description, "product analytics")
    assert (proposal.alternatives, proposal.job_id, proposal.created_by) == (["Mixpanel", "Amplitude"], started.id, USER_ID)
    # A proposal is the user's to accept: the project's own description has not moved.
    unchanged = await store.projects.get(WorkspaceScope(WORKSPACE_ID), PROJECT_ID)
    assert unchanged is not None and unchanged.product == project.product
    prompt = next(
        p.content for m in seen[0] if isinstance(m, ModelRequest) for p in m.parts if isinstance(p, UserPromptPart)
    )
    assert SITE in str(prompt) and "Onboarding software for small teams." in str(prompt)


@pytest.mark.record_store
@pytest.mark.component
async def test_a_site_that_could_not_be_read_fails_the_reading_and_stores_nothing(store: Store, project: Project):
    started = await start_analysis(store, SETTINGS, project, USER_ID, SITE)
    llm, _ = replying("READ: no\nBRIEF: Probably a tool for acme things.", store=store)
    await execute_analysis(store, llm, SETTINGS, SCOPE, started.id, url=SITE)
    failed = await store.jobs.get(SCOPE, started.id)
    assert failed is not None and (failed.state, failed.error) == (JobState.failed, UNREADABLE)
    assert await store.product_analyses.latest(SCOPE) is None


@pytest.mark.record_store
@pytest.mark.component
async def test_an_outage_or_a_removed_project_ends_the_reading_with_its_reason(store: Store, project: Project):
    first = await start_analysis(store, SETTINGS, project, USER_ID, SITE)
    await execute_analysis(store, unreachable(), SETTINGS, SCOPE, first.id, url=SITE)
    down = await store.jobs.get(SCOPE, first.id)
    assert down is not None and (down.state, down.error) == (JobState.failed, OUTAGE)

    second = await start_analysis(store, SETTINGS, project, USER_ID, SITE)
    await store.db["projects"].delete_one({"_id": PROJECT_ID})
    llm, seen = replying(_lines(READING), store=store)
    await execute_analysis(store, llm, SETTINGS, SCOPE, second.id, url=SITE)
    gone = await store.jobs.get(SCOPE, second.id)
    assert gone is not None and (gone.state, gone.error) == (JobState.failed, PROJECT_GONE)
    assert seen == []


@pytest.mark.record_store
@pytest.mark.component
async def test_the_queued_task_runs_the_reading_under_a_lease(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    started = await start_analysis(store, SETTINGS, project, USER_ID, SITE)
    llm, seen = replying(_lines(READING), store=store)
    made: list[dict[str, object]] = []

    def llm_for(*args: object, **kwargs: object) -> LlmRun:
        made.append(kwargs)
        return llm

    # The task builds its own store, settings and model; each is swapped for the test's.
    monkeypatch.setattr(analysis, "Store", lambda: store)
    monkeypatch.setattr(analysis, "get_settings", lambda: SETTINGS)
    monkeypatch.setattr(analysis, "LlmRun", llm_for)

    async with store.leases.hold(f"product_analysis:{started.id}"):
        # Another worker holds the job: this delivery is a duplicate and does nothing.
        await analysis_task(WORKSPACE_ID, PROJECT_ID, started.id, SITE)
    assert seen == []

    assert await queue.run() == 1
    done = await store.jobs.get(SCOPE, started.id)
    assert done is not None and done.state == JobState.done
    assert llm.closed, "the model's connections are closed when the task ends"
    assert made == [{"workspace_id": WORKSPACE_ID, "project_id": PROJECT_ID, "job_id": started.id}]
