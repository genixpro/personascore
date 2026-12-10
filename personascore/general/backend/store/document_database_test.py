"""Local installations share repository semantics with the hosted backend."""

import pytest

from personascore.general.backend.store.document_database import DocumentDatabase
from personascore.general.backend.store.filesystem_engine import FilesystemEngine
from personascore.general.backend.store.store import Store
from personascore.general.backend.store.workspaces import Workspace
from personascore.ontology.backend.scope import WorkspaceScope

pytestmark = pytest.mark.integration


async def test_installations_share_memberships_and_idempotent_wallet(tmp_path):
    def open_store():
        return Store(DocumentDatabase(FilesystemEngine(tmp_path), str(tmp_path)))

    store = open_store()
    await store.ensure_indexes()
    workspace = Workspace(id="workspace_shared", name="Shared", created_by="alice", personal_for="alice")
    await store.workspaces.insert(workspace)
    scope = WorkspaceScope(workspace.id)
    assert await store.teams.bootstrap(scope, "alice")
    other = open_store()
    assert [member.user_id for member in await other.teams.roster(scope)] == ["alice"]
    first = await store.wallet.open(scope)
    assert await other.wallet.open(scope) == first
