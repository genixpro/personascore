"""Local installations share repository semantics with the hosted backend."""

import pytest

from personascore.general.backend.store.document_database import DocumentDatabase
from personascore.general.backend.store.filesystem_engine import FilesystemEngine
from personascore.general.backend.store.orgs import Org
from personascore.general.backend.store.store import Store
from personascore.ontology.backend.scope import OrgScope

pytestmark = pytest.mark.integration


async def test_installations_share_memberships_and_idempotent_wallet(tmp_path):
    def open_store():
        return Store(DocumentDatabase(FilesystemEngine(tmp_path), str(tmp_path)))

    store = open_store()
    await store.ensure_indexes()
    org = Org(id="org_shared", name="Shared", created_by="alice", personal_for="alice")
    await store.orgs.insert(org)
    scope = OrgScope(org.id)
    assert await store.teams.bootstrap(scope, "alice")
    other = open_store()
    assert [member.uid for member in await other.teams.roster(scope)] == ["alice"]
    first = await store.wallet.open(scope)
    assert await other.wallet.open(scope) == first
