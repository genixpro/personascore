"""The scoped repository: every read and write stays inside the project it was given.

Tested once here, through the personas collection, for every collection built on it.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import BaseModel, Field

from personascore.general.backend.store import Store
from personascore.general.backend.store.personas import Persona, PersonaPatch
from personascore.ontology.backend.scope import ProjectScope

pytestmark = [pytest.mark.record_store, pytest.mark.component]

MINE = ProjectScope(workspace_id="workspace_a", project_id="proj_1")
SIBLING = ProjectScope(workspace_id="workspace_a", project_id="proj_2")
# The same project id under another workspace: a scope built from a forged or stale workspace.
FORGED = ProjectScope(workspace_id="workspace_b", project_id="proj_1")


def _persona(persona_id: str, scope: ProjectScope = MINE, minute: int = 0) -> Persona:
    # An explicit time per document: two made in the same millisecond would otherwise have no order to test.
    return Persona(
        id=persona_id,
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        name="Head of Product",
        created_by="u1",
        created_at=datetime(2026, 3, 5, 10, minute, tzinfo=UTC),
    )


async def test_a_document_is_stored_under_its_id_and_read_back_equal(store: Store):
    persona = await store.personas.insert(MINE, _persona("per_1"))
    doc = await store.db["personas"].find_one({"_id": "per_1"})
    assert doc is not None and doc["project_id"] == "proj_1"
    assert await store.personas.get(MINE, "per_1") == persona


async def test_a_document_cannot_be_written_outside_the_scope(store: Store):
    with pytest.raises(ValueError, match="not to the scope's proj_2"):
        await store.personas.insert(SIBLING, _persona("per_1"))
    assert await store.personas.count(MINE) == 0
    assert await store.personas.count(SIBLING) == 0


async def test_another_project_or_organization_sees_nothing(store: Store):
    await store.personas.insert(MINE, _persona("per_1"))
    for other in (SIBLING, FORGED):
        assert await store.personas.get(other, "per_1") is None
        assert await store.personas.list(other) == []
        assert await store.personas.count(other) == 0


async def test_another_scope_cannot_change_or_delete_a_document(store: Store):
    await store.personas.insert(MINE, _persona("per_1"))
    for other in (SIBLING, FORGED):
        assert await store.personas.update(other, "per_1", PersonaPatch(name="Planted")) is None
        assert await store.personas.delete(other, "per_1") is False
    kept = await store.personas.get(MINE, "per_1")
    assert kept is not None and kept.name == "Head of Product"


async def test_list_is_in_the_order_made_and_can_be_reversed(store: Store):
    for n in (1, 2, 3):
        await store.personas.insert(MINE, _persona(f"per_{n}", minute=n))
    assert [p.id for p in await store.personas.list(MINE)] == ["per_1", "per_2", "per_3"]
    assert [p.id for p in await store.personas.list(MINE, newest_first=True)] == ["per_3", "per_2", "per_1"]


async def test_update_validates_each_field_and_never_moves_a_document(store: Store):
    await store.personas.insert(MINE, _persona("per_1"))
    changed = await store.personas.update(MINE, "per_1", PersonaPatch(name="VP Product", default_committee_weight=4))
    assert changed is not None and (changed.name, changed.default_committee_weight) == ("VP Product", 4)
    with pytest.raises(ValueError, match="default_committee_weight"):
        await store.personas.update(
            MINE, "per_1", PersonaPatch(default_committee_weight=4).model_copy(update={"default_committee_weight": 9})
        )
    with pytest.raises(ValueError, match="never moves"):
        await store.personas.update(MINE, "per_1", _persona("per_1", SIBLING))

    class UnknownField(BaseModel):
        """A typed patch for an unsupported field."""

        unfamiliar: int = Field(default=1, description="A field personas do not store.")

    with pytest.raises(ValueError, match="no updatable field"):
        await store.personas.update(MINE, "per_1", UnknownField(unfamiliar=2))


async def test_delete_removes_only_the_named_document(store: Store):
    await store.personas.insert(MINE, _persona("per_1"))
    await store.personas.insert(MINE, _persona("per_2"))
    assert await store.personas.delete(MINE, "per_1") is True
    assert await store.personas.delete(MINE, "per_1") is False
    assert [p.id for p in await store.personas.list(MINE)] == ["per_2"]


async def test_a_page_reads_only_the_requested_window_in_one_project(store: Store):
    """The first unseen ID starts the next bounded database read, even if its predecessor disappears."""
    from personascore.general.backend.store.store_testing import SCOPE, persona

    for value in ("per_c", "per_a", "per_b"):
        await store.personas.insert(SCOPE, persona(value, name=value))
    rows, cursor = await store.personas.page(SCOPE, None, 2)
    assert [p.id for p in rows] == ["per_a", "per_b"]
    assert cursor == "per_b"
    await store.personas.delete(SCOPE, cursor)
    rows, cursor = await store.personas.page(SCOPE, cursor, 2)
    assert [p.id for p in rows] == ["per_c"]
    assert cursor is None


async def test_a_rejected_merged_record_is_never_written(store: Store):
    """Field-level validation must not allow a duplicate seat to reach storage."""
    from personascore.general.backend.store.committees import Committee, CommitteeMember, CommitteePatch

    member = CommitteeMember(persona_id="per_1", authoring_weight=1)
    team = Committee(
        id="com_first",
        workspace_id=MINE.workspace_id,
        project_id=MINE.project_id,
        name="Buyers",
        members=[member],
        created_by="u1",
    )
    await store.committees.insert(MINE, team)
    with pytest.raises(ValueError, match="more than once"):
        await store.committees.update(MINE, team.id, CommitteePatch(members=[member, member]))
    assert await store.committees.get(MINE, team.id) == team


async def test_concurrent_independent_changes_to_one_document_are_both_kept(store: Store):
    """A retry merges against the latest state after another writer changes the record."""
    import asyncio

    persona = await store.personas.insert(MINE, _persona("per_a"))
    await asyncio.gather(
        store.personas.update(MINE, persona.id, PersonaPatch(name="Buyer")),
        store.personas.update(MINE, persona.id, PersonaPatch(default_committee_weight=3)),
    )
    updated = await store.personas.get(MINE, persona.id)
    assert updated is not None and (updated.name, updated.default_committee_weight) == ("Buyer", 3)
