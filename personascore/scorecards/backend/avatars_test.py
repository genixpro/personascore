"""Scorecard avatar jobs draw one bounded picture per scorecard, once, and leave the card usable whatever happens."""

import base64
import json
from io import BytesIO

import pytest
from PIL import Image
from pydantic_ai import BinaryImage, ModelResponse, TextPart
from pydantic_ai.messages import FilePart, ModelMessage, ModelRequest, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from personascore.general.backend import work
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.llm_testing import fast_retry, replying
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.general.backend.store.scorecards import ScorecardAuthoringSource
from personascore.general.backend.store.store_testing import SCOPE, committee, persona, scorecard, scorecard_avatar
from personascore.general.backend.work.jobs import JobRefusedError
from personascore.ontology.backend.enums import JobKind, ScorecardSourceKind
from personascore.scorecards.backend import avatars
from personascore.scorecards.backend.avatars import (
    ACCENTS,
    NOTHING,
    AvatarConcept,
    accent_for,
    execute_avatar,
    kept_subject,
    on_creation,
    request_avatar,
)

UID = "user_1"


def drawing() -> tuple[LlmRun, list[str]]:
    """A model that answers the designer with a price tag and the illustrator with a tall purple image.

    Returns the run and the list its prompts are recorded in, in the order they were asked.
    """
    source = BytesIO()
    Image.new("RGB", (800, 900), "purple").save(source, "PNG")
    replies = [
        ModelResponse(parts=[TextPart('{"subject":"A price tag\\n with a looped   string."}')]),
        ModelResponse(parts=[FilePart(BinaryImage(data=source.getvalue(), media_type="image/png"))]),
    ]
    prompts: list[str] = []

    def answer(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        request = messages[-1]
        assert isinstance(request, ModelRequest)
        prompts.extend(str(part.content) for part in request.parts if isinstance(part, UserPromptPart))
        return replies.pop(0)

    model = FunctionModel(answer, profile={"supports_image_output": True, "supports_json_schema_output": True})
    return LlmRun(model=model, retry=fast_retry()), prompts


@pytest.mark.component
@pytest.mark.record_store
async def test_a_duplicate_delivery_keeps_the_first_avatar_and_asks_the_model_nothing(
    store: Store, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """One job stores one bounded WebP for the card's scorecard_id; a second delivery finds the job over and spends nothing."""
    card = await store.scorecards.insert(SCOPE, scorecard())
    job = await request_avatar(store, Settings(), card, UID)
    llm, prompts = drawing()
    monkeypatch.setattr(avatars, "Store", lambda: store)
    monkeypatch.setattr(avatars, "LlmRun", lambda *args, **kwargs: llm)
    # While another worker holds the job's lease, a delivery of the same task does nothing.
    async with store.leases.hold(f"scorecard_avatar:{job.id}"):
        await avatars.avatar_task(SCOPE.workspace_id, SCOPE.project_id, job.id)
    assert prompts == [], "a delivery that lost the lease must not reach the model"
    await queue.run()
    await execute_avatar(store, llm, Settings(), SCOPE, job.id)
    assert len(prompts) == 2, "the designer and the illustrator are each asked once, by the first delivery only"
    saved = await store.scorecard_avatars.for_scorecard(SCOPE, card.scorecard_id)
    assert saved is not None and saved.job_id == job.id
    assert saved.subject == "A price tag with a looped string.", "the object is kept on one line"
    with Image.open(BytesIO(base64.b64decode(saved.image.split(",")[1]))) as thumbnail:
        assert (thumbnail.format, thumbnail.size) == ("WEBP", (320, 320))
    finished = await store.jobs.get(SCOPE, job.id)
    assert finished is not None and finished.state == "done" and finished.done == 2
    assert llm.closed


@pytest.mark.component
@pytest.mark.record_store
async def test_the_designer_reads_the_card_and_the_illustrator_gets_the_colour_code_chose(store: Store):
    """The card's own words and the project's used objects reach the designer; the accent comes from the scorecard_id."""
    await store.personas.insert(SCOPE, persona(name="Purchasing agent"))
    card = await store.scorecards.insert(
        SCOPE, scorecard(name="Pricing page for buyers", description="Is the cost clear before talking to sales?")
    )
    await store.scorecard_avatars.keep(SCOPE, scorecard_avatar(scorecard_id="scl_other", subject="A padlock."))
    job = await request_avatar(store, Settings(), card, UID)
    llm, prompts = drawing()
    await execute_avatar(store, llm, Settings(), SCOPE, job.id)
    told = json.loads(prompts[0].split("\n", 1)[1])
    assert told["scorecard"] == "Pricing page for buyers"
    assert told["what_it_judges"] == "Is the cost clear before talking to sales?"
    assert told["questions"] == ["Is there relevance?", "Is there proof?"]
    assert told["written_for"] == ["Purchasing agent"]
    assert told["objects_already_used"] == ["A padlock."]
    art = json.loads(prompts[1])
    accent = accent_for(card.scorecard_id)
    assert art == {"object": "A price tag with a looped string.", "accent": f"{accent} {ACCENTS[accent]}"}


@pytest.mark.component
@pytest.mark.record_store
async def test_a_card_with_an_avatar_refuses_another_job(store: Store):
    """A replayed request cannot replace an established picture or spend on a second one."""
    card = await store.scorecards.insert(SCOPE, scorecard())
    await store.scorecard_avatars.keep(SCOPE, scorecard_avatar(scorecard_id=card.scorecard_id))
    with pytest.raises(JobRefusedError, match="already has an avatar"):
        await request_avatar(store, Settings(), card, UID)
    assert await store.jobs.count(SCOPE) == 0


@pytest.mark.component
@pytest.mark.record_store
async def test_a_card_whose_avatar_is_being_drawn_refuses_a_second_job(store: Store):
    """Two tabs opening Scoring at once start one job between them."""
    card = await store.scorecards.insert(SCOPE, scorecard())
    await request_avatar(store, Settings(), card, UID)
    with pytest.raises(JobRefusedError, match="already running"):
        await request_avatar(store, Settings(), card, UID)
    assert await store.jobs.count(SCOPE) == 1


@pytest.mark.component
@pytest.mark.record_store
async def test_a_workspace_at_its_daily_avatar_cap_is_refused(store: Store):
    """The avatar cap, not another job kind's, is the brake on what a workspace spends on pictures in a day."""
    settings = Settings(max_avatar_runs_per_day=1)
    first = await store.scorecards.insert(SCOPE, scorecard())
    second = await store.scorecards.insert(SCOPE, scorecard("card_2", scorecard_id="scl_2"))
    await request_avatar(store, settings, first, UID)
    with pytest.raises(JobRefusedError, match="1 times in the last 24 hours"):
        await request_avatar(store, settings, second, UID)


@pytest.mark.component
@pytest.mark.record_store
async def test_a_job_delivered_after_the_avatar_exists_finishes_without_a_model_request(store: Store):
    """A queue delay that outlasts another job's success ends quietly and keeps the picture already there."""
    card = await store.scorecards.insert(SCOPE, scorecard())
    job = await request_avatar(store, Settings(), card, UID)
    kept = await store.scorecard_avatars.keep(SCOPE, scorecard_avatar(scorecard_id=card.scorecard_id))
    llm, calls = replying()
    await execute_avatar(store, llm, Settings(), SCOPE, job.id)
    finished = await store.jobs.get(SCOPE, job.id)
    assert finished is not None and finished.state == "done" and not calls
    assert await store.scorecard_avatars.for_scorecard(SCOPE, card.scorecard_id) == kept


@pytest.mark.component
@pytest.mark.record_store
async def test_a_removed_scorecard_fails_its_pending_avatar_job(store: Store):
    """A card gone between queueing and delivery spends nothing and leaves a finished job, not a running one."""
    card = await store.scorecards.insert(SCOPE, scorecard())
    job = await request_avatar(store, Settings(), card, UID)
    await store.scorecards.delete(SCOPE, card.id)
    llm, calls = replying()
    await execute_avatar(store, llm, Settings(), SCOPE, job.id)
    ended = await store.jobs.get(SCOPE, job.id)
    assert ended is not None and ended.state == "failed" and not calls


@pytest.mark.component
@pytest.mark.record_store
async def test_a_designer_that_names_no_object_fails_the_job_before_any_picture_is_drawn(store: Store):
    """An empty proposal is not sent to the image model: the costly request is made only for a real object."""
    card = await store.scorecards.insert(SCOPE, scorecard())
    job = await request_avatar(store, Settings(), card, UID)
    llm, calls = replying('{"subject":"  \\n   "}')
    await execute_avatar(store, llm, Settings(), SCOPE, job.id)
    ended = await store.jobs.get(SCOPE, job.id)
    assert ended is not None and ended.state == "failed" and ended.error == NOTHING
    assert len(calls) == 1, "only the designer was asked"
    assert await store.scorecard_avatars.for_scorecard(SCOPE, card.scorecard_id) is None


@pytest.mark.component
@pytest.mark.record_store
async def test_an_unreachable_queue_does_not_lose_the_new_scorecard(store: Store, monkeypatch: pytest.MonkeyPatch):
    """Saving a card succeeds even when its avatar cannot be queued; the next visit to Scoring asks again."""
    from unittest.mock import AsyncMock

    card = await store.scorecards.insert(SCOPE, scorecard())
    monkeypatch.setattr(avatars, "request_avatar", AsyncMock(side_effect=ConnectionError))
    assert await on_creation(store, Settings(), card, UID) is None
    assert await store.scorecards.get(SCOPE, card.id) == card


@pytest.mark.component
@pytest.mark.record_store
async def test_creation_replayed_returns_the_job_already_started(store: Store):
    """A retried create request shows the same job's progress instead of failing or starting a second picture."""
    card = await store.scorecards.insert(SCOPE, scorecard())
    first = await on_creation(store, Settings(), card, UID)
    again = await on_creation(store, Settings(), card, UID)
    assert first is not None and again is not None and again.id == first.id
    assert await store.jobs.count(SCOPE) == 1
    assert first.kind == JobKind.scorecard_avatar and first.target_id == card.scorecard_id


@pytest.mark.component
@pytest.mark.record_store
@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (ScorecardAuthoringSource(), "no one in particular"),
        (
            ScorecardAuthoringSource(kind=ScorecardSourceKind.personas, persona_ids=["per_gone"]),
            "personas no longer in the project",
        ),
        (ScorecardAuthoringSource(kind=ScorecardSourceKind.committee, committee_id="com_1"), ["Buyer", "Engineer"]),
    ],
)
async def test_the_designer_is_told_whom_the_card_was_written_for(
    store: Store, source: ScorecardAuthoringSource, expected: list[str] | str
):
    """A committee is told as its members in its own order; a card with no source, or a departed one, gets words."""
    await store.personas.insert(SCOPE, persona("per_2", name="Engineer"))
    await store.personas.insert(SCOPE, persona("per_1", name="Buyer"))
    await store.committees.insert(SCOPE, committee())
    card = await store.scorecards.insert(SCOPE, scorecard(authoring_source=source))
    job = await request_avatar(store, Settings(), card, UID)
    llm, prompts = drawing()
    await execute_avatar(store, llm, Settings(), SCOPE, job.id)
    assert json.loads(prompts[0].split("\n", 1)[1])["written_for"] == expected


@pytest.mark.unit
def test_a_scorecard_always_gets_the_same_accent_and_a_library_uses_all_four():
    """The colour is a function of the scorecard_id alone, so it survives every redraw of the grid and spreads evenly."""
    assert accent_for("scl_1") == accent_for("scl_1")
    seen = {accent_for(f"scl_{n}") for n in range(40)}
    assert seen == set(ACCENTS), f"forty cards should use every house colour, got {sorted(seen)}"


@pytest.mark.unit
def test_a_proposed_object_is_kept_as_one_short_line():
    """Line breaks and runs of spaces are collapsed and a long description is cut, so the art brief stays small."""
    assert kept_subject(AvatarConcept(subject="  A door \n\n ajar.  ")) == "A door ajar."
    long = kept_subject(AvatarConcept(subject="word " * 200))
    assert len(long) <= avatars.SUBJECT_MAX and not long.endswith(" ")


@pytest.mark.component
@pytest.mark.record_store
async def test_self_hosted_artwork_requires_an_image_provider_before_queueing(store: Store):
    card = await store.scorecards.insert(SCOPE, scorecard())
    settings = Settings(deployment_preset="local", image_generation_model="anthropic:text-only")
    with pytest.raises(JobRefusedError, match="IMAGE_GENERATION_MODEL"):
        await request_avatar(store, settings, card, UID)
    assert await store.jobs.count(SCOPE) == 0
