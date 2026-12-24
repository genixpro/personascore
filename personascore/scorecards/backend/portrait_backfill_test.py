"""The one-time portrait regeneration lists first, replaces only old-style portraits and keeps every name."""

import asyncio
from types import SimpleNamespace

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


async def test_a_failed_drawing_is_reported_and_the_batch_carries_on(
    store: Store, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """One model failure leaves that listing pending for a re-run and does not stop the others."""
    await seed_directory(store)
    calls: list[str] = []

    async def draw(_llm: object, _settings: object, subject: Subject, _judge: object) -> PersonaCharacter:
        calls.append(subject.seed)
        if len(calls) == 1:
            raise RuntimeError("the image model refused")
        return PersonaCharacter(first_name=subject.first_name or "Invented", portrait=NEW, face=NEW)

    monkeypatch.setattr(portrait_backfill, "draw_character", draw)
    llm, _ = replying()
    assert await regenerate(store, Settings(), llm, apply=True, limit=10) == (3, 2)
    assert f"Failed {calls[0]}: the image model refused" in capsys.readouterr().out
    assert [key for key, _ in portrait_backfill.pending(await store.directory.listings(), None)] == [calls[0]]


async def test_a_listing_approved_again_during_the_drawing_is_reported_as_skipped(
    store: Store, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """The batch says which listing it left alone, so an operator knows a re-run is still needed for it."""
    await seed_directory(store)
    theirs = PersonaCharacter(first_name="Theirs", portrait="data:image/webp;base64,T0xE")

    async def draw(_llm: object, _settings: object, subject: Subject, _judge: object) -> PersonaCharacter:
        # Another writer replaces the listing's content while this portrait is being drawn.
        current = (await published(store))[subject.seed]
        assert await store.directory.replace_character(subject.seed, current.snapshot_version, theirs)
        return PersonaCharacter(first_name="Ours", portrait=NEW, face=NEW)

    monkeypatch.setattr(portrait_backfill, "draw_character", draw)
    llm, _ = replying()
    assert await regenerate(store, Settings(), llm, apply=True, limit=10) == (3, 0)
    assert "the listing changed while its portrait was drawn" in capsys.readouterr().out
    assert all(entry.character == theirs for entry in (await published(store)).values()), "no newer content was lost"


@pytest.fixture
def installation(store: Store, monkeypatch: pytest.MonkeyPatch) -> Store:
    """Point the command at the test store and keep it from closing the connections the test still uses."""

    async def keep_open() -> None:
        return None

    monkeypatch.setattr(portrait_backfill, "Store", lambda: store)
    monkeypatch.setattr(portrait_backfill, "close_clients", keep_open)
    return store


async def test_the_command_lists_what_is_pending_and_what_the_run_cost(
    installation: Store, capsys: pytest.CaptureFixture[str]
):
    """Run without --apply, the command is an inventory: it names each listing and changes none."""
    await seed_directory(installation)
    before = await published(installation)
    await portrait_backfill.run(apply=False, limit=5, listing=None)
    out = capsys.readouterr().out
    assert out.count("Pending listing_") == 3 and "Pending at start: 3. Redrawn: 0. Estimated model cost: $0.00." in out
    assert await published(installation) == before


async def test_a_hosted_run_waits_for_the_database_before_reading_listings(
    installation: Store, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """A cloud job's network can come up after the container, so the command probes until the database answers."""
    await seed_directory(installation)
    answers = iter([False, True])
    naps: list[float] = []

    async def ready() -> bool:
        return next(answers)

    async def nap(seconds: float) -> None:
        naps.append(seconds)

    monkeypatch.setattr(
        portrait_backfill, "get_settings", lambda: Settings().model_copy(update={"runtime_environment": "cloud"})
    )
    monkeypatch.setattr(portrait_backfill, "database_ready", ready)
    # Only this module's waiting is replaced: the event loop's own sleep must keep yielding to other tasks.
    monkeypatch.setattr(portrait_backfill, "asyncio", SimpleNamespace(timeout=asyncio.timeout, sleep=nap))
    await portrait_backfill.run(apply=False, limit=5, listing=None)
    assert naps == [2] and "Pending at start: 3." in capsys.readouterr().out


async def test_applying_without_an_image_model_stops_before_anything_is_read(
    installation: Store, monkeypatch: pytest.MonkeyPatch
):
    """An installation that cannot draw is told which setting is missing instead of failing listing by listing."""
    unable = Settings().model_copy(update={"deployment_preset": "local", "image_generation_model": "none"})
    monkeypatch.setattr(portrait_backfill, "get_settings", lambda: unable)
    with pytest.raises(SystemExit, match="IMAGE_GENERATION_MODEL"):
        await portrait_backfill.run(apply=True, limit=5, listing=None)


def test_the_command_line_changes_nothing_unless_apply_is_given(monkeypatch: pytest.MonkeyPatch):
    """The default invocation is the inventory with a small batch size; --apply, --limit and --listing opt in."""
    asked: list[dict[str, object]] = []

    async def run(**options: object) -> None:
        asked.append(options)

    monkeypatch.setattr(portrait_backfill, "run", run)
    monkeypatch.setattr("sys.argv", ["portrait_backfill"])
    portrait_backfill.main()
    monkeypatch.setattr("sys.argv", ["portrait_backfill", "--apply", "--limit", "2", "--listing", "abc"])
    portrait_backfill.main()
    assert asked == [
        {"apply": False, "limit": 5, "listing": None},
        {"apply": True, "limit": 2, "listing": "abc"},
    ]
