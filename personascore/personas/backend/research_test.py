"""Persona research: what the write-up keeps from a model's answer, when a run may start, and what the job records.

The model is a double that answers as a provider with web tools does (research_testing.py), and redirect links
are resolved from a table, so nothing here searches, opens a page or reaches a model.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, ToolCallPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from personascore.conftest import PROJECT_ID, USER_ID, WORKSPACE_ID
from personascore.general.backend import work
from personascore.general.backend.billing.billing_testing import fund
from personascore.general.backend.billing.catalog import RESEARCH
from personascore.general.backend.billing.usage import offer
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.llm_testing import fast_retry, unreachable
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.general.backend.store.jobs import Job
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, claim, job, persona
from personascore.general.backend.store.store_testing import research as saved_research
from personascore.general.backend.work.jobs import INTERRUPTED, JOB_LIMIT
from personascore.ontology.backend.enums import Backing, ClaimKind, EvidenceKind, JobKind, JobState, ResearchModule
from personascore.ontology.backend.stored import now
from personascore.personas.backend import research
from personascore.personas.backend.parallel_research import EvidenceList, ParallelSearchError, Passage
from personascore.personas.backend.research import (
    CUT_OFF,
    EVIDENCE_REVIEW_INCOMPLETE,
    INSTRUCTIONS,
    LABELS,
    NOTHING_FOUND,
    OUTAGE,
    PERSONA_GONE,
    SEARCH_OUTAGE,
    TASK,
    UNEXPECTED,
    ResearchRefusedError,
    Workbench,
    execute_research,
    kind_of,
    prompt_for,
    read_answer,
    research_persona,
    research_task,
    site_of,
    start_research,
    write_up,
)
from personascore.personas.backend.research_testing import (
    LINK,
    PAGES,
    answer,
    lines_of,
    locate,
    provider_response,
    researching,
)

SETTINGS = Settings()
BREAKS = "Event tracking breaks without warning when the front end changes."
SPRAWL = "Nobody owns the event names, so the numbers stop being trusted."
CREDITS = "The startup credits run out and the bill jumps."
SPRINT = "Setting it up will eat a sprint the roadmap cannot spare."
THREAD, BLOG, PRICING = f"{LINK}thread", f"{LINK}blog", f"{LINK}pricing"

ANSWER = answer(pains=[BREAKS, SPRAWL], triggers=[CREDITS], objections=[SPRINT])
RESPONSE = provider_response(
    ANSWER,
    {BREAKS: [THREAD, BLOG], SPRAWL: [THREAD], CREDITS: [PRICING]},
    searches=["product analytics frustrations reddit"],
    titles={THREAD: "reddit.com", BLOG: "Mixpanel vs Amplitude", PRICING: "justpricing.com"},
)


# ---------------------------------------------------------------------------- from the answer to the write-up


@pytest.mark.unit
def test_the_answer_is_read_line_by_line_whatever_the_model_wraps_its_labels_in():
    text = """Here is what I found:

ROLE: Owns the roadmap. Answers for adoption.
1. PAIN: Tracking breaks without warning.
- **Pain:** Nobody owns the event names.
2) trigger : The credits run out.
**OBJECTION**: Setup will eat a sprint.
OBJECTION:
A closing remark that is not a statement: it has no label at the start.
ROLE: A second role line."""
    assert read_answer(text) == answer(
        role_summary="Owns the roadmap. Answers for adoption.",
        pains=["Tracking breaks without warning.", "Nobody owns the event names."],
        triggers=["The credits run out."],
        objections=["Setup will eat a sprint."],
    )
    assert read_answer(lines_of(ANSWER)) == ANSWER
    assert read_answer("") == answer(role_summary="")


@pytest.mark.unit
async def test_assessed_finding_keeps_provider_citation_and_model_reason():
    found = await write_up(
        read_answer(f"PAIN: {BREAKS} | confidence 4 | Two accounts describe this."), [RESPONSE], locate=locate
    )
    claim = found.claims[0]
    assert claim.statement == BREAKS and claim.source_ids
    assert claim.confidence and claim.confidence.level == 4
    assert claim.confidence.reason == "Two accounts describe this."


@pytest.mark.unit
async def test_each_claim_gets_the_pages_the_provider_tied_to_it_under_their_own_addresses():
    found = await write_up(ANSWER, [RESPONSE], locate=locate)
    assert [(c.id, c.kind, c.statement) for c in found.claims] == [
        ("claim_1", ClaimKind.pain, BREAKS),
        ("claim_2", ClaimKind.pain, SPRAWL),
        ("claim_3", ClaimKind.trigger, CREDITS),
        ("claim_4", ClaimKind.objection, SPRINT),
    ]
    # Each page is listed once, however many claims cite it, under the address the redirect link leads to.
    assert [(s.id, s.url, s.domain, s.title, s.kind) for s in found.sources] == [
        ("src_1", PAGES[THREAD], "reddit.com", "", EvidenceKind.practitioner_account),
        ("src_2", PAGES[BLOG], "userpilot.com", "Mixpanel vs Amplitude", EvidenceKind.other),
        ("src_3", PAGES[PRICING], "justpricing.com", "", EvidenceKind.other),
    ]
    assert [c.source_ids for c in found.claims] == [["src_1", "src_2"], ["src_1"], ["src_3"], []]
    assert found.searches == ["product analytics frustrations reddit"]
    assert (found.role_summary, found.role_source_ids) == ("Owns the roadmap and answers for adoption.", [])


@pytest.mark.unit
async def test_a_statement_the_provider_tied_to_nothing_is_kept_without_sources():
    # The model's own say-so is not a source: with no citations at all, every claim is a hypothesis.
    found = await write_up(ANSWER, [provider_response(ANSWER, {})], locate=locate)
    assert len(found.claims) == 4 and all(c.source_ids == [] for c in found.claims)
    assert found.sources == []


@pytest.mark.unit
async def test_a_link_that_leads_nowhere_keeps_its_site_and_one_with_nothing_to_show_is_dropped():
    dead, blank = f"{LINK}dead", f"{LINK}blank"
    response = provider_response(ANSWER, {BREAKS: [dead, blank]}, titles={dead: "g2.com", blank: "Some page"})
    found = await write_up(ANSWER, [response], locate=locate)
    assert [(s.url, s.domain, s.kind) for s in found.sources] == [(None, "g2.com", EvidenceKind.practitioner_account)]
    assert found.claims[0].source_ids == ["src_1"]


@pytest.mark.unit
async def test_a_redirect_link_may_not_smuggle_in_a_private_address():
    async def hostile(url: str) -> str | None:
        return "http://169.254.169.254/latest/meta-data"

    found = await write_up(ANSWER, [provider_response(ANSWER, {BREAKS: [THREAD]})], locate=hostile)
    assert found.sources == [] and found.claims[0].source_ids == []


@pytest.mark.unit
async def test_only_the_first_few_claims_of_each_kind_are_kept_and_blank_ones_dropped():
    many = answer(pains=[f"Pain number {n}." for n in range(8)] + ["  "], triggers=["  ", "One trigger."])
    found = await write_up(many, [provider_response(many, {})], locate=locate)
    assert [c.statement for c in found.claims] == [f"Pain number {n}." for n in range(5)] + ["One trigger."]


@pytest.mark.unit
def test_a_capitalised_label_is_read_without_its_colon_but_prose_is_not():
    # Gemini Flash dropped the colons in a live run (docs/design/persona-wizard.md, evaluation): every line still
    # began with its label in capitals. A sentence that merely starts with the word, in its own case, is not a line.
    text = """ROLE Leads the customer success team.
PAIN Health scores lag behind the customer's real mood.
- TOOL They live in the CRM.
Role models matter to them.
Pain is a strong word."""
    assert read_answer(text) == answer(
        role_summary="Leads the customer success team.",
        pains=["Health scores lag behind the customer's real mood."],
        triggers=[],
        objections=[],
        tools=["They live in the CRM."],
    )


@pytest.mark.unit
def test_the_instructions_give_each_label_with_its_colon_and_no_brackets():
    # Writing "PAIN [pains]:" and asking for the brackets to be left out made the model leave out the colons too.
    for label in ("ROLE", *(label for label in LABELS if label != "DEMOGRAPHIC"), "DEMOGRAPHIC_DATA"):
        assert f"\n{label}: " in INSTRUCTIONS
    assert "[" not in INSTRUCTIONS.split("\nDEMOGRAPHIC_DATA:", 1)[0]


@pytest.mark.unit
def test_the_sections_beyond_the_first_four_are_read_from_their_own_labels():
    text = "DEMOGRAPHIC: Most lead a team of two to five.\n- TOOL: They live in Jira.\n**Buying**: They ask a peer first."
    assert read_answer(text) == answer(
        role_summary="",
        demographics=["Most lead a team of two to five."],
        tools=["They live in Jira."],
        buying_steps=["They ask a peer first."],
    )


@pytest.mark.unit
async def test_a_line_from_a_section_the_persona_did_not_ask_for_is_dropped():
    """The model proposes, code decides: whatever it writes for a section left out is never stored."""
    mixed = answer(pains=[BREAKS], tools=["They live in Jira."], demographics=["Most lead a team of two to five."])
    asked = [ResearchModule.role, ResearchModule.tools]
    found = await write_up(mixed, [provider_response(mixed, {})], research_modules=asked, locate=locate)
    assert [(c.kind, c.statement) for c in found.claims] == [(ClaimKind.tool, "They live in Jira.")]


@pytest.mark.unit
async def test_the_new_sections_keep_their_first_few_lines_in_the_fixed_section_order():
    many = answer(
        buying_steps=[f"Step {n}." for n in range(5)],
        demographics=[f"Fact {n}." for n in range(6)],
        tools=[f"Tool {n}." for n in range(6)],
    )
    every = list(ResearchModule)
    found = await write_up(many, [provider_response(many, {})], research_modules=every, locate=locate)
    assert [c.statement for c in found.claims] == (
        [f"Fact {n}." for n in range(4)] + [f"Tool {n}." for n in range(4)] + [f"Step {n}." for n in range(3)]
    )


@pytest.mark.unit
def test_a_site_is_read_from_the_address_or_from_a_title_that_names_one():
    assert site_of("https://www.reddit.com/r/SaaS/", "anything") == "reddit.com"
    assert site_of(None, "Reddit.com") == "reddit.com"
    assert site_of(None, "Mixpanel vs Amplitude") == ""
    assert kind_of("reddit.com") == EvidenceKind.practitioner_account
    assert kind_of("ux.stackexchange.com") == EvidenceKind.practitioner_account, "a site's own subdomains count"
    assert kind_of("notreddit.com") == EvidenceKind.other
    assert kind_of("") == EvidenceKind.other


@pytest.mark.record_store
@pytest.mark.component
async def test_the_prompt_describes_the_role_and_the_kind_of_product_but_never_names_the_product(project: Project):
    text = prompt_for(persona(description="Answers to the CEO for adoption."), project)
    assert "Head of Product" in text and "Answers to the CEO for adoption." in text
    assert "Onboarding software for small teams." in text
    assert "acme.example" not in text and "Acme onboarding" not in text


@pytest.mark.record_store
@pytest.mark.component
async def test_the_prompt_names_the_sections_the_persona_chose(project: Project):
    chosen = persona(research_modules=[ResearchModule.role, ResearchModule.demographics])
    assert '"research_modules": [\n  "role",\n  "demographics"\n ]' in prompt_for(chosen, project)


@pytest.mark.record_store
@pytest.mark.component
async def test_consumer_research_uses_household_context(store: Store, project: Project):
    from personascore.personas.backend.personas import add_persona
    from personascore.personas.backend.schemas import PersonaCreate

    shopper = await add_persona(
        store,
        SETTINGS,
        SCOPE,
        USER_ID,
        PersonaCreate.model_validate(
            {
                "name": "First-time stroller shopper",
                "segment": "Parents shopping for their first stroller",
                "purchase_context": "consumer",
            }
        ),
    )
    stored = await store.personas.get(SCOPE, shopper.id)
    assert stored is not None
    assert '"purchase_context": "consumer"' in prompt_for(stored, project)
    assert '"audience_segment": "Parents shopping for their first stroller"' in prompt_for(stored, project)


# ---------------------------------------------------------------------------- starting a run


async def _persona(store: Store, persona_id: str = "per_1"):
    return await store.personas.insert(SCOPE, persona(persona_id))


async def _started(store: Store) -> Job:
    return await start_research(store, SETTINGS, await _persona(store), USER_ID)


@pytest.mark.record_store
@pytest.mark.component
async def test_starting_research_records_a_queued_job_and_queues_the_task(store: Store, queue: work.MemoryQueue):
    started = await _started(store)
    assert (started.state, started.kind, started.target_id) == (JobState.queued, JobKind.research, "per_1")
    assert (started.done, started.total, started.created_by) == (0, 2, USER_ID)
    assert await store.jobs.get(SCOPE, started.id) == started
    (queued,) = queue.named(TASK)
    assert queued.payload == {"workspace_id": WORKSPACE_ID, "project_id": PROJECT_ID, "job_id": started.id}
    assert [e["topics"] for e in await store.events.since(PROJECT_ID, 0, 10)] == [["jobs", "personas"]]


@pytest.mark.record_store
@pytest.mark.component
async def test_a_persona_is_researched_by_one_run_at_a_time_while_others_may_start(store: Store, queue: work.MemoryQueue):
    first = await _persona(store, "per_1")
    second = await _persona(store, "per_2")
    await fund(store, SCOPE.workspace, RESEARCH)  # The first run is the free one; the second is paid for.
    await start_research(store, SETTINGS, first, USER_ID)
    with pytest.raises(ResearchRefusedError, match="already being researched"):
        await start_research(store, SETTINGS, first, USER_ID)
    await start_research(store, SETTINGS, second, USER_ID)
    assert len(queue.named(TASK)) == 2


@pytest.mark.record_store
@pytest.mark.component
async def test_a_run_left_unfinished_past_the_limit_no_longer_blocks_the_persona(store: Store):
    stale = job("job_stale", kind=JobKind.research, target_id="per_1", state=JobState.running)
    await store.jobs.insert(SCOPE, stale.model_copy(update={"created_at": now() - JOB_LIMIT - timedelta(minutes=1)}))
    await _started(store)
    expired = await store.jobs.get(SCOPE, "job_stale")
    assert expired is not None and (expired.state, expired.error) == (JobState.failed, INTERRUPTED)


@pytest.mark.record_store
@pytest.mark.component
async def test_the_organization_s_daily_cap_refuses_the_next_run(store: Store):
    earlier = job("job_earlier", kind=JobKind.research, target_id="per_9", state=JobState.done)
    await store.jobs.insert(SCOPE, earlier.model_copy(update={"created_at": now() - timedelta(hours=2)}))
    one_a_day = Settings(max_research_runs_per_day=1)
    target = await _persona(store)
    with pytest.raises(ResearchRefusedError, match="started 1 research runs in the last 24 hours"):
        await start_research(store, one_a_day, target, USER_ID)
    # A run from more than a day ago no longer counts.
    await store.jobs.delete(SCOPE, earlier.id)
    await store.jobs.insert(SCOPE, earlier.model_copy(update={"created_at": now() - timedelta(hours=25)}))
    await start_research(store, one_a_day, target, USER_ID)


# ---------------------------------------------------------------------------- doing the work


@pytest.mark.record_store
@pytest.mark.component
async def test_a_run_stores_what_was_found_with_its_sources_and_finishes_the_job(store: Store, project: Project):
    settings = Settings(model_analysis="gemini-3.8-flash", model_research="gemini-4-neon")
    target = await _persona(store)
    quote = await offer(store, settings, SCOPE, "research", target.id)
    assert quote.model == "gemini-4-neon"
    started = await start_research(store, settings, target, USER_ID, quote.id)
    llm, seen = researching(RESPONSE, store)
    llm.cost_usd = 0.1218
    await execute_research(Workbench(store, llm, settings, locate), SCOPE, started.id)

    found = await store.research.latest_for(SCOPE, "per_1")
    assert found is not None
    assert (found.persona_id, found.job_id, found.model, found.created_by) == (
        "per_1",
        started.id,
        "gemini-4-neon",
        USER_ID,
    )
    assert [c.statement for c in found.findings] == [BREAKS, SPRAWL, CREDITS]
    assert [c.statement for c in found.hypotheses] == [SPRINT], "kept, and never among the findings"
    assert [found.backing(c) for c in found.claims] == [Backing.first_hand, Backing.first_hand, Backing.cited, Backing.none]
    assert [s.url for s in found.sources] == [PAGES[THREAD], PAGES[BLOG], PAGES[PRICING]]
    assert found.searches == ["product analytics frustrations reddit"]
    assert found.researched_modules == persona().research_modules, (
        "the research records the research_modules it was asked for"
    )

    done = await store.jobs.get(SCOPE, started.id)
    assert done is not None and (done.state, done.stage, done.done, done.total) == (JobState.done, "", 2, 2)
    assert done.cost_usd == 0.1218 and done.started_at is not None and done.finished_at is not None
    # One request did it all; the model was told who to research and nothing about the product's name.
    (request,) = seen
    prompts = [p.content for m in request if isinstance(m, ModelRequest) for p in m.parts if isinstance(p, UserPromptPart)]
    assert len(prompts) == 1 and "Head of Product" in str(prompts[0]) and "acme.example" not in str(prompts[0])


@pytest.mark.record_store
@pytest.mark.integration
@pytest.mark.parametrize("incomplete_review", [False, True])
async def test_parallel_research_cites_only_retrieved_passages(
    store: Store, project: Project, monkeypatch, incomplete_review: bool
):
    settings = Settings(model_research="gemini-4-neon", parallel_api_key="offline")
    modules = [*persona().research_modules, ResearchModule.demographics]
    target = await store.personas.insert(SCOPE, persona(research_modules=modules))
    started = await start_research(store, settings, target, USER_ID)
    url = "https://engineering.example.com/analytics"
    excerpt = "Our Head of Product owns the roadmap. We lost tracking after releasing a redesigned checkout."
    figure = "Product managers in Canada, 2025: 400 jobs"
    record = (
        '{"data":{"kind":"statistic","metric":"employment_count","population":"Product managers",'
        '"geography":"Canada","start_year":2025,"coverage":"broader","unit":"people",'
        '"statistic":"count","value":400},"quotes":["' + figure + '"]}'
    )
    searched = []

    async def collect(*args, **kwargs):
        searched.append(True)
        return EvidenceList(
            [
                Passage("E1", url, "The analytics we lost", excerpt, ("practitioner write-ups",), None),
                Passage(
                    "E2", "https://stats.example.com/jobs", "Employment", figure, ("government and official data",), None
                ),
            ],
            ["Head of Product practitioner write-ups"],
        )

    monkeypatch.setattr(research, "collect_evidence", collect)

    def proposal(label: str, statement: str, quote: str, source: str = "E1", scope: str = "example"):
        return {"label": label, "statement": statement, "scope": scope, "evidence": [{"id": source, "quote": quote}]}

    proposals = [
        proposal("ROLE", "Owns the roadmap.", "Head of Product owns the roadmap"),
        proposal("ROLE", "Owns the roadmap.", "Head of Product owns the roadmap"),
        proposal("PAIN", BREAKS, "lost tracking after releasing"),
        proposal("TRIGGER", CREDITS, "lost tracking after releasing", "E99"),
        proposal("TRIGGER", CREDITS, "lost tracking after releasing"),
        proposal("OBJECTION", SPRINT, "This quote was never retrieved."),
        proposal("DEMOGRAPHIC_DATA", record, figure, "E2", "statistic"),
        proposal("DEMOGRAPHIC_DATA", record.replace("400", "800"), figure, "E2", "statistic"),
    ]
    seen = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(list(messages))
        if len(seen) == 1:
            return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"findings": proposals})])
        decisions = [
            {"number": 1, "verdict": "supported"},
            {"number": 2, "verdict": "supported"},
            {"number": 3, "verdict": "unsupported"},
            {"number": 4, "verdict": "context"},
            {"number": 5, "verdict": "context"},
        ]
        if incomplete_review:
            decisions.pop()
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"decisions": decisions})])

    llm = LlmRun(store, model=FunctionModel(respond))
    await execute_research(Workbench(store, llm, settings), SCOPE, started.id)

    assert searched == [True]
    found = await store.research.latest_for(SCOPE, "per_1")
    request, review = seen
    assert excerpt in str(request) and "acme.example" not in str(request)
    assert CREDITS in str(review) and excerpt in str(review) and "E99" not in str(review)
    if incomplete_review:
        assert found is None
        failed = await store.jobs.get(SCOPE, started.id)
        assert failed is not None and failed.state == JobState.failed and failed.error == EVIDENCE_REVIEW_INCOMPLETE
        return
    assert found is not None
    assert found.model == "gemini-4-neon"
    assert [claim.statement for claim in found.claims] == [BREAKS]
    assert [(source.url, source.excerpts) for source in found.sources] == [
        (url, [excerpt]),
        ("https://stats.example.com/jobs", [figure]),
    ]
    assert found.demographics is not None and len(found.demographics) == 1
    assert found.searches == ["Head of Product practitioner write-ups"]


@pytest.mark.record_store
@pytest.mark.integration
@pytest.mark.parametrize("failure", [SEARCH_OUTAGE, NOTHING_FOUND, CUT_OFF])
async def test_parallel_failure_preserves_the_last_report(store: Store, project: Project, monkeypatch, failure: str):
    settings = Settings(parallel_api_key="offline")
    started = await _started(store)
    previous = await store.research.insert(SCOPE, saved_research())

    async def collect(*args, **kwargs):
        if failure == SEARCH_OUTAGE:
            raise ParallelSearchError("Search unavailable.")
        if failure == NOTHING_FOUND:
            return EvidenceList([], [])
        return EvidenceList([Passage("E1", "https://research.example/blog", "", "A report of budgeting.", (), None)], [])

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        assert failure == CUT_OFF
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"findings": []})], finish_reason="length")

    monkeypatch.setattr(research, "collect_evidence", collect)
    await execute_research(Workbench(store, LlmRun(store, model=FunctionModel(respond)), settings), SCOPE, started.id)
    failed = await store.jobs.get(SCOPE, started.id)
    assert failed is not None and failed.state == JobState.failed and failed.error == failure
    assert await store.research.latest_for(SCOPE, "per_1") == previous


@pytest.mark.record_store
@pytest.mark.component
async def test_parallel_research_rejects_a_persona_from_a_different_project(project: Project):
    settings = Settings(parallel_api_key="offline")
    llm, calls = researching(ModelResponse(parts=[]))
    with pytest.raises(ValueError, match="different project"):
        await research_persona(llm, settings, persona(project_id="proj_elsewhere"), project)
    assert calls == []


@pytest.mark.record_store
@pytest.mark.integration
@pytest.mark.parametrize("evidence", ["excerpt", "page", "none"])
async def test_a_full_refresh_replaces_legacy_demographics_with_verified_data_or_a_gap(
    store: Store, project: Project, evidence: str, monkeypatch
):
    quote_text = "Analysts in Canada, 2025: 400 jobs"
    opened = []

    async def read_page(self, url):
        opened.append(url)
        return SimpleNamespace(text=quote_text)

    monkeypatch.setattr(research.PageReader, "open_page", read_page)
    asked = [ResearchModule.role, ResearchModule.demographics]
    target = await store.personas.insert(SCOPE, persona("per_1", research_modules=asked))
    await store.research.insert(
        SCOPE,
        saved_research(researched_modules=asked, claims=[claim(kind=ClaimKind.demographic)]),
    )
    started = await start_research(store, SETTINGS, target, USER_ID)
    line = (
        '{"data":{"kind":"statistic","metric":"employment_count","population":"Analysts",'
        '"geography":"Canada","start_year":2025,"coverage":"broader","unit":"people",'
        '"statistic":"count","value":400},"quotes":["Analysts in Canada, 2025: 400 jobs"]}'
    )
    output = replace(answer(), demographic_data=[line])
    response = provider_response(
        output,
        {line: [BLOG]} if evidence != "none" else {},
        excerpts={BLOG: [quote_text]} if evidence == "excerpt" else {},
    )
    llm, _ = researching(response, store)
    await execute_research(Workbench(store, llm, SETTINGS, locate), SCOPE, started.id)

    latest = await store.research.latest_for(SCOPE, "per_1")
    assert latest is not None and latest.job_id == started.id
    assert latest.claims == [] and latest.demographics is not None
    assert len(latest.demographics) == int(evidence != "none")
    if evidence != "none":
        assert latest.demographics[0].data.metric == "employment_count"
        assert latest.sources[0].excerpts == [quote_text]
    assert bool(opened) == (evidence == "page")
    previous = await store.research.get(SCOPE, "res_1")
    assert previous is not None and previous.demographics is None


@pytest.mark.record_store
@pytest.mark.component
async def test_progress_reaches_the_project_s_event_stream_at_every_step(store: Store, project: Project):
    started = await _started(store)
    before = await store.events.latest_seq(PROJECT_ID)
    llm, _ = researching(RESPONSE, store)
    await execute_research(Workbench(store, llm, SETTINGS, locate), SCOPE, started.id)
    topics = [set(e["topics"]) for e in await store.events.since(PROJECT_ID, before, 50)]
    # Started, searched, sources checked, done: the persona's screens are told each time.
    assert len(topics) >= 4 and all(t == {"personas", "jobs"} for t in topics)


@pytest.mark.record_store
@pytest.mark.component
async def test_researching_new_settings_delivers_only_the_selected_modules(store: Store, project: Project):
    """The background worker uses the saved choice and discards findings from disabled modules."""
    target = await _persona(store)
    quote = await offer(store, SETTINGS, SCOPE, "research", target.id)
    research_modules = [ResearchModule.role, ResearchModule.tools]
    started = await start_research(store, SETTINGS, target, USER_ID, quote.id, research_modules=research_modules)
    tool = "They use spreadsheets to reconcile event definitions."
    response = provider_response(answer(pains=[BREAKS], tools=[tool]), {BREAKS: [THREAD], tool: [THREAD]})
    llm, _ = researching(response, store)
    await execute_research(Workbench(store, llm, SETTINGS, locate), SCOPE, started.id)

    found = await store.research.latest_for(SCOPE, target.id)
    assert found is not None and found.job_id == started.id
    assert found.researched_modules == research_modules
    assert [claim.statement for claim in found.findings] == [tool]


@pytest.mark.record_store
@pytest.mark.component
async def test_a_queue_outage_leaves_the_saved_settings_ready_to_retry(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """If the queue is unavailable, fail the job, release the price and keep the selection for a retry."""
    target = await _persona(store)
    quote = await offer(store, SETTINGS, SCOPE, "research", target.id)
    research_modules = [ResearchModule.role, ResearchModule.tools]

    async def unavailable(*_args: object, **_kwargs: object) -> bool:
        """Simulate transport failure before the task arrives."""
        raise ConnectionError("Queue unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(research, "enqueue", unavailable)
        with pytest.raises(ConnectionError, match="Queue unavailable"):
            await start_research(store, SETTINGS, target, USER_ID, quote.id, research_modules=research_modules)
    found = await store.jobs.get(SCOPE, quote.job_id)
    assert found is not None and found.state == JobState.failed
    saved = await store.personas.get(SCOPE, target.id)
    assert saved is not None and saved.research_modules == research_modules
    retry = await offer(store, SETTINGS, SCOPE, "research", target.id)
    assert retry.free, "the failed run released the workspace's free research"
    assert (await start_research(store, SETTINGS, saved, USER_ID, retry.id)).state == JobState.queued


@pytest.mark.record_store
@pytest.mark.component
async def test_a_second_request_cannot_start_while_the_first_is_saving(store: Store, project: Project):
    """The per-persona lease prevents starts from racing between the active check and job creation."""
    target = await _persona(store)
    async with store.leases.hold(f"research_start:{target.id}"):
        with pytest.raises(ResearchRefusedError, match="already being requested"):
            await start_research(store, SETTINGS, target, USER_ID)
    assert await store.jobs.count(SCOPE) == 0


@pytest.mark.record_store
@pytest.mark.component
async def test_researching_again_writes_a_new_research_and_keeps_the_old(store: Store, project: Project):
    first = await _started(store)
    llm, _ = researching(RESPONSE, store)
    await execute_research(Workbench(store, llm, SETTINGS, locate), SCOPE, first.id)
    target = await store.personas.get(SCOPE, "per_1")
    assert target is not None
    await fund(store, SCOPE.workspace, RESEARCH)  # The first run was the free one; the second is paid for.
    second = await start_research(store, SETTINGS, target, USER_ID)
    again = answer(pains=["A newer finding."])
    llm_again, _ = researching(provider_response(again, {"A newer finding.": [THREAD]}), store)
    await execute_research(Workbench(store, llm_again, SETTINGS, locate), SCOPE, second.id)
    assert await store.research.count(SCOPE) == 2
    latest = await store.research.latest_for(SCOPE, "per_1")
    assert latest is not None and latest.job_id == second.id and [c.statement for c in latest.claims] == ["A newer finding."]


@pytest.mark.record_store
@pytest.mark.component
async def test_an_answer_with_nothing_in_it_fails_the_run_and_stores_nothing(store: Store, project: Project):
    started = await _started(store)
    empty = answer()
    llm, _ = researching(provider_response(empty, {}), store)
    await execute_research(Workbench(store, llm, SETTINGS, locate), SCOPE, started.id)
    failed = await store.jobs.get(SCOPE, started.id)
    assert failed is not None and (failed.state, failed.error) == (JobState.failed, NOTHING_FOUND)
    assert await store.research.count(SCOPE) == 0


@pytest.mark.record_store
@pytest.mark.component
async def test_an_answer_cut_off_at_the_output_limit_fails_the_run_and_stores_nothing(store: Store, project: Project):
    """A model that runs out of output mid-answer has skipped modules, so its partial answer is not research."""
    started = await _started(store)
    llm, _ = researching(replace(RESPONSE, finish_reason="length"), store)
    await execute_research(Workbench(store, llm, SETTINGS, locate), SCOPE, started.id)
    failed = await store.jobs.get(SCOPE, started.id)
    assert failed is not None and (failed.state, failed.error) == (JobState.failed, CUT_OFF)
    assert await store.research.count(SCOPE) == 0


@pytest.mark.record_store
@pytest.mark.component
async def test_the_research_call_leaves_room_to_reason_and_write_every_module(store: Store, project: Project):
    """Gemini spent about 9,000 tokens reasoning before writing eight modules, past the old 8,000 limit."""
    started = await _started(store)
    limits: list[int | None] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        limits.append((info.model_settings or {}).get("max_tokens"))
        return RESPONSE

    llm = LlmRun(store, model=FunctionModel(respond), retry=fast_retry())
    await execute_research(Workbench(store, llm, SETTINGS, locate), SCOPE, started.id)
    assert limits and all(limit is not None and limit >= 32_000 for limit in limits)


@pytest.mark.record_store
@pytest.mark.component
async def test_a_model_outage_fails_the_run_and_says_so(store: Store, project: Project):
    started = await _started(store)
    await execute_research(Workbench(store, unreachable(), SETTINGS, locate), SCOPE, started.id)
    failed = await store.jobs.get(SCOPE, started.id)
    assert failed is not None and (failed.state, failed.error) == (JobState.failed, OUTAGE)


@pytest.mark.record_store
@pytest.mark.component
async def test_an_unexpected_failure_ends_the_run_with_a_plain_message(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    started = await _started(store)

    async def broken(*args: object, **kwargs: object):
        raise RuntimeError("disk full at /var/secret/path")

    monkeypatch.setattr(research, "write_up", broken)
    llm, _ = researching(RESPONSE, store)
    await execute_research(Workbench(store, llm, SETTINGS, locate), SCOPE, started.id)
    failed = await store.jobs.get(SCOPE, started.id)
    # The exception's own text goes to the log, never to the user.
    assert failed is not None and (failed.state, failed.error) == (JobState.failed, UNEXPECTED)


@pytest.mark.record_store
@pytest.mark.component
async def test_a_persona_removed_while_queued_fails_the_run_without_calling_the_model(store: Store, project: Project):
    started = await _started(store)
    await store.personas.delete(SCOPE, "per_1")
    llm, seen = researching(RESPONSE, store)
    await execute_research(Workbench(store, llm, SETTINGS, locate), SCOPE, started.id)
    failed = await store.jobs.get(SCOPE, started.id)
    assert failed is not None and (failed.state, failed.error) == (JobState.failed, PERSONA_GONE)
    assert seen == []


@pytest.mark.record_store
@pytest.mark.component
async def test_a_second_delivery_of_a_finished_run_changes_nothing(store: Store, project: Project):
    started = await _started(store)
    llm, _ = researching(RESPONSE, store)
    await execute_research(Workbench(store, llm, SETTINGS, locate), SCOPE, started.id)
    llm_again, seen = researching(RESPONSE, store)
    await execute_research(Workbench(store, llm_again, SETTINGS, locate), SCOPE, started.id)
    assert seen == [] and await store.research.count(SCOPE) == 1
    # A job of another kind, or none at all, is not this task's to run.
    scoring = await store.jobs.insert(SCOPE, job("job_scoring"))
    await execute_research(Workbench(store, llm_again, SETTINGS, locate), SCOPE, scoring.id)
    await execute_research(Workbench(store, llm_again, SETTINGS, locate), SCOPE, "job_gone")
    assert seen == []


@pytest.mark.record_store
@pytest.mark.component
async def test_the_queued_task_runs_the_job_under_a_lease(
    store: Store, project: Project, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    started = await _started(store)
    llm, seen = researching(RESPONSE, store)
    # The task builds its own store, settings and model; each is swapped for the test's. The redirect service is
    # swapped too, since the task resolves links for real.
    monkeypatch.setattr(research, "Store", lambda: store)
    monkeypatch.setattr(research, "get_settings", lambda: SETTINGS)
    made: list[dict[str, object]] = []

    def llm_for(*args: object, **kwargs: object) -> LlmRun:
        made.append(kwargs)
        return llm

    async def resolve(urls: object, *, locate: object = None) -> dict[str, str | None]:
        return dict(PAGES)

    monkeypatch.setattr(research, "LlmRun", llm_for)
    monkeypatch.setattr(research, "resolve_links", resolve)

    async with store.leases.hold(f"research:{started.id}"):
        # Another worker holds the run: this delivery is a duplicate and does nothing.
        await research_task(WORKSPACE_ID, PROJECT_ID, started.id)
    assert seen == []

    assert await queue.run() == 1
    done = await store.jobs.get(SCOPE, started.id)
    assert done is not None and done.state == JobState.done
    assert llm.closed, "the model's connections are closed when the task ends"
    # Every model call is logged against the run's workspace, project and job, for cost and tracing.
    assert made == [{"workspace_id": WORKSPACE_ID, "project_id": PROJECT_ID, "job_id": started.id}]
