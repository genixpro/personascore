"""Persistent project colors across creation, import retries, deletion, and legacy score history."""

import asyncio
from datetime import UTC, datetime

import pytest

from personascore.general.backend.store import Store
from personascore.general.backend.store.personas import PersonaPatch
from personascore.general.backend.store.store_testing import SCOPE, persona
from personascore.ontology.backend.scope import ProjectScope

pytestmark = [pytest.mark.component, pytest.mark.record_store]
SIBLING = ProjectScope(workspace_id=SCOPE.workspace_id, project_id="proj_sibling")


async def test_retried_imports_and_concurrent_personas_keep_permanent_colors(store: Store):
    """Each project's first four reservations are distinct, even across retries and deletion."""
    await store.persona_colors.ensure_indexes()
    first = await store.personas.insert_once(SCOPE, persona("per_first"))
    assert first.persona_color == "coral"
    following = await asyncio.gather(*(store.personas.insert(SCOPE, persona(f"per_{i}")) for i in range(3)))
    assert {item.persona_color for item in following} == {"teal", "butter", "lilac"}
    assert (await store.personas.insert_once(SCOPE, persona("per_first"))).persona_color == "coral"
    await store.personas.delete(SCOPE, following[0].id)
    assert (await store.personas.insert(SCOPE, persona("per_fifth"))).persona_color == "coral"
    assert (await store.personas.insert(SIBLING, persona("per_other", **SIBLING.filter()))).persona_color == "coral"


async def test_older_personas_keep_their_colors_after_repeated_backfill(store: Store):
    """Color assignments survive a rename and a second pass through the project."""
    await store.persona_colors.ensure_indexes()
    for pid in ("per_b", "per_a"):
        doc = persona(pid, created_at=datetime(2026, 1, 1, tzinfo=UTC)).to_record()
        del doc["persona_color"]
        await store.db["personas"].insert_one(doc)
    await store.persona_colors.backfill(SCOPE)
    await store.personas.update(SCOPE, "per_b", PersonaPatch(name="New name"))
    await store.persona_colors.backfill(SCOPE)
    renamed = await store.personas.get(SCOPE, "per_b")
    assert renamed is not None and renamed.persona_color == "teal"
