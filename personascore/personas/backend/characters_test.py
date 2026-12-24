"""Character jobs cast in code, keep the best-scored candidate and never replace the persona's professional title."""

import base64
import json
from io import BytesIO

import pytest
from PIL import Image

from personascore.general.backend import work
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.general.backend.store.personas import PersonaPatch
from personascore.general.backend.store.store_testing import SCOPE, persona
from personascore.ontology.backend.character import PersonaCharacter
from personascore.personas.backend import characters
from personascore.personas.backend.characters import (
    CANDIDATES,
    PortraitScore,
    Subject,
    cast,
    choose,
    draw_character,
    execute_character,
    portrait_prompt,
    request_character,
)
from personascore.personas.backend.characters_testing import SHEET, studio

pytestmark = [pytest.mark.component, pytest.mark.record_store]


def colour_of(portrait: str) -> tuple[int, int, int]:
    with Image.open(BytesIO(base64.b64decode(portrait.split(",")[1]))) as image:
        return image.convert("RGB").resize((1, 1)).getpixel((0, 0))  # pyright: ignore[reportReturnType]


def subject(**fields: object) -> Subject:
    base = {
        "job_title": "Customer Support Representative",
        "segment": "Software",
        "description": "Answers tickets.",
        "seed": "per_1",
        "accent": "#F2604E",
        "first_initial": "F",
    }
    return Subject(**(base | fields))  # pyright: ignore[reportArgumentType]


async def test_duplicate_delivery_keeps_the_generated_identity(
    store: Store, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """An invented name, a portrait and its face crop appear together, and a duplicate delivery spends nothing."""
    llm, prompts = studio()
    member = await store.personas.insert(SCOPE, persona())
    job = await request_character(store, Settings(), member, member.created_by)
    monkeypatch.setattr(characters, "Store", lambda: store)
    monkeypatch.setattr(characters, "LlmRun", lambda *args, **kwargs: llm)
    async with store.leases.hold(f"character:{job.id}"):
        await characters.character_task(SCOPE.workspace_id, SCOPE.project_id, job.id)
    assert not prompts, "a delivery that cannot take the lease asks the model nothing"
    monkeypatch.setattr(characters, "_judge_source", [])
    await queue.run()
    assert llm.closed
    assert len(prompts) == 2, "without a judge there is nothing to choose between, so one candidate is drawn"
    saved = await store.personas.get(SCOPE, member.id)
    assert saved and saved.character and saved.name == member.name
    assert saved.character.first_name == "Fizz"
    with Image.open(BytesIO(base64.b64decode(saved.character.portrait.split(",")[1]))) as thumbnail:
        assert (thumbnail.format, thumbnail.size) == ("WEBP", (320, 320))
    assert saved.character.face, "a new portrait carries the head crop small chips show"
    finished = await store.jobs.get(SCOPE, job.id)
    assert finished and finished.state == "done"
    await execute_character(store, llm, Settings(), SCOPE, job.id)
    assert len(prompts) == 2, "a second delivery finds the portrait saved and spends nothing"


async def test_the_highest_scoring_candidate_without_defects_is_kept():
    """Three concepts are drawn; a candidate with a drawing defect loses even to a lower-scoring clean one."""
    llm, prompts = studio()
    judged: list[str] = []

    async def judge(_llm: LlmRun, _settings: Settings, job_title: str, raw: bytes) -> PortraitScore:
        judged.append(job_title)
        with Image.open(BytesIO(raw)) as image:
            red, green, _blue = image.convert("RGB").getpixel((0, 0))  # pyright: ignore[reportGeneralTypeIssues]
        if green > red:  # green: the highest appeal, but a third hand
            return PortraitScore(total=90, defect_floor=30)
        return PortraitScore(total=70 if red > 200 else 60, defect_floor=72)  # orange beats purple

    character = await draw_character(llm, Settings(), subject(), judge)
    assert len(prompts) == 1 + CANDIDATES and judged == ["Customer Support Representative"] * CANDIDATES
    red, green, blue = colour_of(character.portrait)
    assert red > 200 and 100 < green < 200 and blue < 60, "the orange candidate is the best one that passed"


@pytest.mark.parametrize(
    ("scores", "kept"),
    [
        ([PortraitScore(60, 70), PortraitScore(65, 70), PortraitScore(64, 70)], 1),
        ([PortraitScore(90, 49), PortraitScore(55, 50), PortraitScore(80, 20)], 1),
        ([PortraitScore(0, 30), PortraitScore(0, 45), PortraitScore(0, 10)], 1),
        ([PortraitScore(0, 30), None, PortraitScore(0, 45)], 1),
        ([None, PortraitScore(51, 60), None], 1),
        ([None, None], 0),
    ],
)
def test_choice_prefers_passing_then_ungraded_then_the_least_defective(scores: list[PortraitScore | None], kept: int):
    """A reject line of 50 on the defects card outranks appeal; a candidate the grader could not read beats a reject."""
    assert choose(scores) == kept


def test_casting_is_fixed_per_persona_and_varied_across_a_panel():
    """Code, not the model, decides who the person is, so a panel is not twelve versions of one face."""
    assert cast("per_1") == cast("per_1")
    panel = [cast(f"per_{n}") for n in range(40)]
    assert {c.gender for c in panel} == {"woman", "man"}
    assert len({c.complexion for c in panel}) >= 6 and len({c.build for c in panel}) >= 5
    assert len({c.face for c in panel}) >= 5 and len({c.hair for c in panel}) >= 10
    assert all(24 <= c.age <= 66 for c in panel)


def test_the_illustrator_is_told_the_job_the_cast_person_and_the_house_frame():
    """The drawing brief states the job cue, the cast person and the frame small chips depend on."""
    casting = cast("per_1")
    sheet = characters.CharacterSheet.model_validate(SHEET)
    text = portrait_prompt(subject(), casting, sheet, sheet.concepts[0])
    for expected in ("Customer Support Representative", casting.complexion, "a telephone headset", "prop 0", "#F2604E"):
        assert expected in text
    assert "cropped at the waist" in text and "centred in the top half" in text
    assert "wears none" not in portrait_prompt(subject(), casting, sheet, sheet.concepts[1])


async def test_an_established_name_survives_a_redraw():
    """Regenerating a portrait changes the picture, never who the persona is called."""
    llm, prompts = studio()
    character = await draw_character(llm, Settings(), subject(first_name="Mara"), None)
    assert character.first_name == "Mara" and '"first_name": "Mara"' in prompts[0]


async def test_an_established_name_decides_the_gender_the_casting_would_have_rolled():
    """A listing called Mara is not redrawn as a man because its id happened to cast one."""
    seed = next(f"listing_{n}" for n in range(50) if cast(f"listing_{n}").gender == "man")
    llm, prompts = studio(SHEET | {"gender": "woman"})
    await draw_character(llm, Settings(), subject(seed=seed, first_name="Mara"), None)
    assert "-year-old woman who works as" in prompts[1]
    llm, prompts = studio()
    await draw_character(llm, Settings(), subject(seed=seed), None)
    assert "-year-old man who works as" in prompts[1], "a designer that names no gender leaves the casting as it was"


def test_a_portrait_without_a_face_crop_serializes_as_it_always_did():
    """Directory versions hash the character, so an older portrait must not gain a field."""
    old = PersonaCharacter(first_name="Lee", portrait="data:image/webp;base64,V0VCUA==")
    assert old.model_dump() == {"first_name": "Lee", "portrait": "data:image/webp;base64,V0VCUA=="}
    assert json.loads(old.model_dump_json()) == old.model_dump()


async def test_deleted_persona_fails_its_pending_character_job(store: Store):
    """A deletion between enqueue and delivery spends nothing and leaves a terminal job."""
    from personascore.general.backend.llm.llm_testing import replying

    member = await store.personas.insert(SCOPE, persona())
    job = await request_character(store, Settings(), member, member.created_by)
    await store.personas.delete(SCOPE, member.id)
    llm, calls = replying()
    await execute_character(store, llm, Settings(), SCOPE, job.id)
    ended = await store.jobs.get(SCOPE, job.id)
    assert ended and ended.state == "failed" and not calls


async def test_failed_dispatch_does_not_lose_the_created_persona(store: Store, monkeypatch: pytest.MonkeyPatch):
    """A team can reopen the saved role even if the queue is unreachable at creation."""
    from unittest.mock import AsyncMock

    member = await store.personas.insert(SCOPE, persona())
    monkeypatch.setattr(characters, "request_character", AsyncMock(side_effect=ConnectionError))
    assert await characters.on_creation(store, Settings(), member, member.created_by) is None
    assert await store.personas.get(SCOPE, member.id) == member


async def test_a_concurrent_start_never_enqueues_a_second_portrait(store: Store):
    """The project member may retry when another tab releases its short-lived start lease."""
    from personascore.general.backend.work.jobs import JobRefusedError

    member = await store.personas.insert(SCOPE, persona())
    async with store.leases.hold(f"character-start:{member.id}"):
        assert await characters.on_creation(store, Settings(), member, member.created_by) is None
    await store.personas.delete(SCOPE, member.id)
    with pytest.raises(JobRefusedError, match="gone"):
        await request_character(store, Settings(), member, member.created_by)
    assert await store.jobs.count(SCOPE) == 0


async def test_a_completed_identity_refuses_another_generation(store: Store):
    """A manually replayed API request cannot replace an established face or charge for a second job."""
    from personascore.general.backend.work.jobs import JobRefusedError

    member = await store.personas.insert(
        SCOPE, persona(character={"first_name": "Lee", "portrait": "data:image/webp;base64,V0VCUA=="})
    )
    with pytest.raises(JobRefusedError, match="already has a character"):
        await request_character(store, Settings(), member, member.created_by)
    assert await store.jobs.count(SCOPE) == 0


async def test_completion_during_a_queue_delay_keeps_the_previous_portrait(store: Store):
    """A job delivered after an identity was restored finishes without making a model request."""
    from personascore.general.backend.llm.llm_testing import replying

    member = await store.personas.insert(SCOPE, persona())
    job = await request_character(store, Settings(), member, member.created_by)
    art = {"first_name": "Lee", "portrait": "data:image/webp;base64,V0VCUA=="}
    await store.personas.update(SCOPE, member.id, PersonaPatch.model_validate({"character": art}))
    llm, calls = replying()
    await execute_character(store, llm, Settings(), SCOPE, job.id)
    finished = await store.jobs.get(SCOPE, job.id)
    assert finished and finished.state == "done" and not calls
