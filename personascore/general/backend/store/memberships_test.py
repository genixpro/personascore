"""The memberships repository: who belongs to which organization, and that re-adding never changes a role."""

from __future__ import annotations

import asyncio

import pytest

from personascore.general.backend.store import Store
from personascore.general.backend.store.memberships import membership_id
from personascore.ontology.backend.enums import MemberRole

pytestmark = [pytest.mark.mongo, pytest.mark.component]


async def test_a_member_is_found_only_in_their_own_organization(store: Store):
    added = await store.memberships.add("org_a", "u1", MemberRole.owner)
    assert added.id == membership_id("org_a", "u1") == "org_a:u1"
    assert added.role == MemberRole.owner
    assert await store.memberships.get("org_a", "u1") == added
    assert await store.memberships.get("org_b", "u1") is None
    assert await store.memberships.get("org_a", "u2") is None


async def test_adding_an_existing_member_keeps_their_role_and_join_time(store: Store):
    first = await store.memberships.add("org_a", "u1", MemberRole.owner)
    again = await store.memberships.add("org_a", "u1", MemberRole.member)
    assert again == first
    assert await store.db["memberships"].count_documents({}) == 1


async def test_a_users_organizations_come_back_in_the_order_they_joined(store: Store):
    await store.memberships.ensure_indexes()
    await store.memberships.add("org_b", "u1", MemberRole.owner)
    await asyncio.sleep(0.002)  # created_at has millisecond precision in MongoDB
    await store.memberships.add("org_a", "u1", MemberRole.member)
    await store.memberships.add("org_c", "u2", MemberRole.owner)
    assert [(m.org_id, m.role) for m in await store.memberships.for_user("u1")] == [
        ("org_b", MemberRole.owner),
        ("org_a", MemberRole.member),
    ]
    assert await store.memberships.for_user("u3") == []
