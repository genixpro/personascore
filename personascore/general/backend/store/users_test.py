"""The UserRecord model reads the users the API has recorded."""

from datetime import UTC, datetime

import pytest

from personascore.general.backend.store.users import UserRecord

# Tests here are at different levels, so each carries its own level (test-tags.toml).
# The model is read in memory; the repository is tested against a real MongoDB.


@pytest.mark.unit
def test_a_recorded_user_reads_back_with_its_uid_as_the_id():
    """The API upserts users by installation user ID; the stored document reads into UserRecord with that user_id as `id`."""
    t = datetime(2026, 1, 2, tzinfo=UTC)
    user = UserRecord.model_validate(
        {"_id": "firebase_uid", "email": "a@example.com", "name": None, "last_seen": t, "created_at": t}
    )
    assert (user.id, user.email, user.last_seen) == ("firebase_uid", "a@example.com", t), f"unexpected user: {user}"


@pytest.mark.component
@pytest.mark.record_store
async def test_record_seen_keeps_the_first_sighting_and_refreshes_the_rest(store):
    """A second sighting updates email and last_seen but keeps created_at from the first."""
    from datetime import timedelta

    from personascore.ontology.backend.stored import now

    first = UserRecord(id="uid_1", email="old@example.com", created_at=now() - timedelta(days=3))
    await store.users.record_seen(first)
    await store.users.record_seen(UserRecord(id="uid_1", email="new@example.com"))
    got = await store.users.get("uid_1")
    assert got is not None, "the user must be recorded"
    assert (got.email, got.created_at) == ("new@example.com", first.created_at), f"unexpected user record: {got}"
