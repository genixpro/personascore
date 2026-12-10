"""Scorecard avatars: one picture per scorecard, kept for good, stored as a WebP address and scoped to its project."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from personascore.conftest import WORKSPACE_ID
from personascore.general.backend.store import Store
from personascore.general.backend.store.scorecard_avatars import ScorecardAvatarRepository
from personascore.general.backend.store.store_testing import SCOPE, scorecard_avatar
from personascore.ontology.backend.scope import ProjectScope


@pytest.mark.unit
@pytest.mark.parametrize(
    "image",
    ["data:image/svg+xml;base64,PHN2Zz4=", "https://example.com/icon.webp", "javascript:alert(1)", ""],
)
def test_an_avatar_image_is_a_webp_data_address_and_nothing_else(image: str):
    """Whatever reaches a browser's `src` was written by our own encoder: no other scheme or format is storable."""
    with pytest.raises(ValidationError):
        scorecard_avatar(image=image)


@pytest.mark.unit
def test_an_avatar_id_is_derived_from_its_scorecard_alone():
    """Two workers that finish the same card's avatar aim at one document, and another card's is elsewhere."""
    first = ScorecardAvatarRepository.avatar_id(SCOPE, "scl_1")
    assert first == ScorecardAvatarRepository.avatar_id(SCOPE, "scl_1")
    assert first != ScorecardAvatarRepository.avatar_id(SCOPE, "scl_2")
    assert first != ScorecardAvatarRepository.avatar_id(
        ProjectScope(workspace_id=WORKSPACE_ID, project_id="proj_other"), "scl_1"
    )


@pytest.mark.record_store
@pytest.mark.component
async def test_the_first_avatar_kept_for_a_scorecard_is_the_one_it_keeps(store: Store):
    """A second picture for the same card is not stored: a card's face never changes once it has one."""
    first = await store.scorecard_avatars.keep(SCOPE, scorecard_avatar(subject="A price tag on a string."))
    second = await store.scorecard_avatars.keep(SCOPE, scorecard_avatar(subject="A padlock."))
    assert second == first, "the later save returns the avatar already kept"
    found = await store.scorecard_avatars.for_scorecard(SCOPE, "scl_1")
    assert found is not None and found.subject == "A price tag on a string."
    assert await store.scorecard_avatars.count(SCOPE) == 1


@pytest.mark.record_store
@pytest.mark.component
async def test_avatars_are_read_by_lineage_within_their_own_project(store: Store):
    """A library reads all its avatars at once, and never another project's."""
    sibling = ProjectScope(workspace_id=WORKSPACE_ID, project_id="proj_sibling")
    await store.scorecard_avatars.keep(SCOPE, scorecard_avatar())
    await store.scorecard_avatars.keep(SCOPE, scorecard_avatar(scorecard_id="scl_2", subject="A padlock."))
    await store.scorecard_avatars.keep(sibling, scorecard_avatar(scope=sibling, scorecard_id="scl_3"))
    here = await store.scorecard_avatars.by_scorecard(SCOPE)
    assert sorted(here) == ["scl_1", "scl_2"]
    assert here["scl_2"].subject == "A padlock."
    assert await store.scorecard_avatars.for_scorecard(SCOPE, "scl_3") is None, "another project's avatar reads as missing"
