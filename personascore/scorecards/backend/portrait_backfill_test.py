"""The one-time portrait regeneration lists first, replaces only old-style portraits and keeps every name."""

import pytest

from personascore.general.backend.config import Settings
from personascore.general.backend.llm.llm_testing import replying
from personascore.general.backend.store import Store
from personascore.general.backend.store.directory import SharedPersonaSnapshot
from personascore.ontology.backend.character import PersonaCharacter
from personascore.personas.backend.characters import Subject
from personascore.personas.backend.editorial import seed_directory
from personascore.scorecards.backend import portrait_backfill
from personascore.scorecards.backend.portrait_backfill import regenerate

pytestmark = [pytest.mark.component, pytest.mark.record_store]

NEW = "data:image/webp;base64,TkVX"


@pytest.fixture
def drawn(monkeypatch: pytest.MonkeyPatch) -> list[Subject]:
    """Stand in for the paid drawing: record who was asked for and return a new-style character."""
    asked: list[Subject] = []

    async def draw(_llm: object, _settings: object, subject: Subject, _judge: object) -> PersonaCharacter:
        asked.append(subject)
        return PersonaCharacter(first_name=subject.first_name or "Invented", portrait=NEW, face=NEW)

    monkeypatch.setattr(portrait_backfill, "draw_character", draw)
    return asked


async def published(store: Store) -> dict[str, SharedPersonaSnapshot]:
    return {listing.id: listing.published for listing in await store.directory.listings() if listing.published}


async def test_inventory_changes_nothing_and_apply_replaces_only_old_portraits(store: Store, drawn: list[Subject]):
    """Without --apply nothing is drawn or written; with it, a bounded batch is replaced and a re-run finishes the rest."""
    await seed_directory(store)
    before = await published(store)
    llm, _ = replying()
    settings = Settings()
    assert await regenerate(store, settings, llm, apply=False, limit=10) == (3, 0)
    assert not drawn and await published(store) == before

    assert await regenerate(store, settings, llm, apply=True, limit=2) == (3, 2)
    after = await published(store)
    changed = [key for key in before if after[key] != before[key]]
    assert len(changed) == 2 and len(drawn) == 2
    for key in changed:
        old, new = before[key], after[key]
        assert old.character and new.character and new.character.first_name == old.character.first_name
        assert new.character.portrait == NEW and new.character.face == NEW
        assert new.snapshot_version != old.snapshot_version
        assert new.snapshot_version == new.versioned().snapshot_version, "the version still hashes the content"
        assert new.model_copy(update={"character": None, "snapshot_version": ""}) == old.model_copy(
            update={"character": None, "snapshot_version": ""}
        ), "nothing but the portrait changed"
    assert {subject.job_title for subject in drawn} == {before[key].name for key in changed}
    assert all(subject.first_name for subject in drawn), "the established name is handed to the designer to keep"

    assert await regenerate(store, settings, llm, apply=True, limit=10) == (1, 1)
    assert await regenerate(store, settings, llm, apply=False, limit=10) == (0, 0)
    assert len(drawn) == 3
    redrawn = await published(store)
    await seed_directory(store)
    assert await published(store) == redrawn, "the next start-up's seeding does not put the old portraits back"


async def test_one_listing_can_be_redrawn_by_id_even_after_it_was_regenerated(store: Store, drawn: list[Subject]):
    """An operator can redo a single portrait that came out badly without touching the others."""
    await seed_directory(store)
    llm, _ = replying()
    await regenerate(store, Settings(), llm, apply=True, limit=10)
    (key, *_rest) = await published(store)
    assert await regenerate(store, Settings(), llm, apply=True, limit=10, listing=key) == (1, 1)
    assert len(drawn) == 4 and drawn[-1].job_title == (await published(store))[key].name


async def test_a_listing_that_changed_while_its_portrait_was_drawn_is_left_alone(store: Store):
    """The swap compares the version that was read, so a reviewer's newer approval is never overwritten."""
    await seed_directory(store)
    (key, snapshot), *_ = (await published(store)).items()
    character = PersonaCharacter(first_name="Mara", portrait=NEW, face=NEW)
    assert not await store.directory.replace_character(key, "an older version", character)
    assert (await published(store))[key] == snapshot
    assert await store.directory.replace_character(key, snapshot.snapshot_version, character)
