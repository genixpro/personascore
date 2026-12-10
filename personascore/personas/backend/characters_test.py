"""Character jobs generate once, persist a bounded portrait and never replace the persona's professional title."""

import base64
from io import BytesIO

import pytest
from PIL import Image
from pydantic_ai import BinaryImage, ModelResponse, TextPart
from pydantic_ai.messages import FilePart
from pydantic_ai.models.function import FunctionModel

from personascore.general.backend import work
from personascore.general.backend.config import Settings
from personascore.general.backend.llm.llm_testing import fast_retry
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.general.backend.store.personas import PersonaPatch
from personascore.general.backend.store.store_testing import SCOPE, persona
from personascore.personas.backend import characters
from personascore.personas.backend.characters import execute_character, request_character

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_duplicate_delivery_keeps_the_generated_identity(
    store: Store, queue: work.MemoryQueue, monkeypatch: pytest.MonkeyPatch
):
    """An invented name and thumbnail appear together, and a duplicate delivery spends nothing."""
    source = BytesIO()
    Image.new("RGB", (800, 900), "purple").save(source, "PNG")
    replies = [
        ModelResponse(parts=[TextPart('{"first_name":"Fizz","design":"An inquisitive adult with short wavy hair"}')]),
        ModelResponse(parts=[FilePart(BinaryImage(data=source.getvalue(), media_type="image/png"))]),
    ]
    model = FunctionModel(
        lambda _messages, _info: replies.pop(0),
        profile={
            "supports_image_output": True,
            "supports_json_schema_output": True,
        },
    )
    llm = LlmRun(model=model, retry=fast_retry())
    member = await store.personas.insert(SCOPE, persona())
    job = await request_character(store, Settings(), member, member.created_by)
    monkeypatch.setattr(characters, "Store", lambda: store)
    monkeypatch.setattr(characters, "LlmRun", lambda *args, **kwargs: llm)
    async with store.leases.hold(f"character:{job.id}"):
        await characters.character_task(SCOPE.workspace_id, SCOPE.project_id, job.id)
    assert len(replies) == 2
    await queue.run()
    await execute_character(store, llm, Settings(), SCOPE, job.id)
    assert llm.closed
    saved = await store.personas.get(SCOPE, member.id)
    assert saved and saved.character and saved.name == member.name
    assert saved.character.first_name == "Fizz"
    with Image.open(BytesIO(base64.b64decode(saved.character.portrait.split(",")[1]))) as thumbnail:
        assert (thumbnail.format, thumbnail.size) == ("WEBP", (320, 320))
    finished = await store.jobs.get(SCOPE, job.id)
    assert finished and finished.state == "done" and not replies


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
