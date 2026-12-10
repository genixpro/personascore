"""Editorial portraits ship in fresh directories and reach the same listings on upgrade."""

import base64
from io import BytesIO

import pytest
from PIL import Image

from personascore.general.backend.store import Store
from personascore.general.backend.store.directory import SharedPersonaSnapshot
from personascore.personas.backend.editorial import seed_directory

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_each_editorial_listing_ships_a_distinct_square_webp(store: Store):
    """The shipped directory displays three real, thumbnail-sized faces on first load."""
    await seed_directory(store)
    faces = [r.published.character for r in await store.directory.listings() if r.published and r.published.character]
    assert len({face.portrait for face in faces}) == 3
    for face in faces:
        with Image.open(BytesIO(base64.b64decode(face.portrait.split(",")[1], validate=True))) as portrait:
            assert (portrait.format, portrait.size) == ("WEBP", (320, 320))
            portrait.load()


async def test_upgrading_the_directory_adds_portraits_in_place(store: Store, monkeypatch: pytest.MonkeyPatch):
    """Keep approved text and listing IDs while giving a portraitless edition its new snapshot_version."""
    install = store.directory.install_reviewed

    async def install_legacy(name: str, profile: SharedPersonaSnapshot):
        await install(name, profile.model_copy(update={"character": None, "description": "Earlier edition"}).versioned())

    with monkeypatch.context() as patch:
        patch.setattr(store.directory, "install_reviewed", install_legacy)
        await seed_directory(store)
    previous = {r.id: r.published for r in await store.directory.listings()}
    await seed_directory(store)
    upgraded = {r.id: r.published for r in await store.directory.listings()}
    assert upgraded.keys() == previous.keys()
    for key, profile in upgraded.items():
        old = previous[key]
        assert profile and old and profile.character
        assert profile == old.model_copy(update={"character": profile.character}).versioned()
    await seed_directory(store)
    assert {r.id: r.published for r in await store.directory.listings()} == upgraded
