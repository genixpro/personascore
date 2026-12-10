"""The organizations repository: storage shape, lookups, and the one-personal-organization-per-user guarantee."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from personascore.general.backend.store import Store
from personascore.general.backend.store.orgs import Org, personal_name


@pytest.mark.unit
@pytest.mark.parametrize(
    ("email", "name", "expected"),
    [
        ("ada@example.com", "Ada Lovelace", "Ada Lovelace's workspace"),
        ("ada@example.com", "  ", "ada's workspace"),
        ("ada@example.com", None, "ada's workspace"),
        (None, None, "My workspace"),
        ("not-an-address", None, "My workspace"),
    ],
)
def test_a_personal_organization_is_named_after_its_user(email: str | None, name: str | None, expected: str):
    assert personal_name(email, name) == expected


@pytest.mark.unit
def test_an_organization_id_must_be_an_org_id():
    with pytest.raises(ValidationError):
        Org(id="proj_1", name="Acme", created_by="u1")
    with pytest.raises(ValidationError):
        Org(id="org_1", name="", created_by="u1")


@pytest.mark.mongo
@pytest.mark.component
async def test_an_organization_is_stored_under_its_id_and_read_back(store: Store):
    org = await store.orgs.insert(Org(id="org_acme", name="Acme", created_by="u1"))
    # The id is the document's `_id`: a second `id` field would mean lookups by id silently miss.
    doc = await store.db["orgs"].find_one({"_id": "org_acme"})
    assert doc is not None
    assert "id" not in doc
    assert await store.orgs.get("org_acme") == org
    assert await store.orgs.get("org_missing") is None


@pytest.mark.mongo
@pytest.mark.component
async def test_get_many_returns_the_matches_oldest_first(store: Store):
    first = await store.orgs.insert(Org(id="org_a", name="A", created_by="u1"))
    await asyncio.sleep(0.002)  # created_at has millisecond precision in MongoDB
    second = await store.orgs.insert(Org(id="org_b", name="B", created_by="u1"))
    assert await store.orgs.get_many(["org_b", "org_missing", "org_a"]) == [first, second]
    assert await store.orgs.get_many([]) == []


@pytest.mark.mongo
@pytest.mark.component
async def test_the_personal_organization_is_created_once_and_never_renamed(store: Store):
    await store.orgs.ensure_indexes()
    first = await store.orgs.ensure_personal("u1", "Ada's workspace")
    assert first.personal_for == "u1"
    assert first.created_by == "u1"
    assert first.id.startswith("org_")
    again = await store.orgs.ensure_personal("u1", "A different name")
    assert again == first
    other = await store.orgs.ensure_personal("u2", "Bob's workspace")
    assert other.id != first.id
    assert await store.db["orgs"].count_documents({}) == 2


@pytest.mark.mongo
@pytest.mark.component
async def test_first_requests_racing_each_other_get_the_same_personal_organization(store: Store):
    await store.orgs.ensure_indexes()
    made = await asyncio.gather(*(store.orgs.ensure_personal("u1", "Ada's workspace") for _ in range(8)))
    assert len({org.id for org in made}) == 1
    assert await store.db["orgs"].count_documents({"personal_for": "u1"}) == 1


@pytest.mark.mongo
@pytest.mark.component
async def test_team_organizations_do_not_collide_on_having_no_personal_user(store: Store):
    await store.orgs.ensure_indexes()
    await store.orgs.insert(Org(id="org_a", name="A", created_by="u1"))
    await store.orgs.insert(Org(id="org_b", name="B", created_by="u1"))
    assert len(await store.orgs.get_many(["org_a", "org_b"])) == 2
