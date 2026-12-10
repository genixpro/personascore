"""An in-memory HTTP client for route tests: the real app, signed in as a chosen user, on the test's own store.

Requests go through httpx's ASGITransport, so no port is opened and the app's lifespan (indexes, the event hub)
does not run. Sign-in is replaced, not exercised: `current_user` has its own tests (tenancy/auth_test.py).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest

from personascore.conftest import USER_ID
from personascore.general.backend.api import app as app_module
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import FileStore, Store, get_files
from personascore.general.backend.tenancy.auth import User, current_user, get_store
from personascore.sites.backend.document_routes import quarantine

TEST_USER = User(user_id=USER_ID, email="t@example.com", name="Tess Tester", email_verified=True)
OTHER_USER = User(user_id="user_other", email="o@example.com", name="Otto Other", email_verified=True)


def _no_files() -> FileStore:
    """Stands in for the file store in a test that did not pass one."""
    raise AssertionError("this route uses stored files: pass files= to api_client")


@asynccontextmanager
async def api_client(
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
    *,
    user: User = TEST_USER,
    settings: Settings | None = None,
    files: FileStore | None = None,
    staging: FileStore | None = None,
) -> AsyncIterator[httpx.AsyncClient]:
    """A client whose every request is made by `user`, against `store`, under `settings` (defaults if None).

    Pass `files` for routes that read or write stored files; without it such a route would use the developer's
    own file store, so it is replaced by one that fails loudly.
    """
    chosen = settings or Settings()
    # create_app reads the settings directly for its CORS middleware, so the module's getter is replaced as well
    # as the route dependency.
    monkeypatch.setattr(app_module, "get_settings", lambda: chosen)
    app = app_module.create_app()
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: user
    app.dependency_overrides[get_settings] = lambda: chosen
    app.dependency_overrides[get_files] = (lambda: files) if files is not None else _no_files
    app.dependency_overrides[quarantine] = (lambda: staging) if staging is not None else _no_files
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client
