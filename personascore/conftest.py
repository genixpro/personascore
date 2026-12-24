"""Shared fixtures. Tests never touch Cloud Storage or the model (Pydantic AI's guard is set below).

By default store tests use MongoDB: the server the developer already runs (MONGODB_URI, or PERSONASCORE_TEST_MONGODB_URI to point
the tests elsewhere). A test session works in its own database, `personascore_test_<random>`, so the app's own
database is never touched, and drops it at the end. The collections are emptied before each test rather than the
database being dropped, because every new collection costs the server open files.

`pscore test` runs the suite on pytest-xdist workers. Each worker is its own process that imports this file, so each
picks its own random database name below and drops it in its own pytest_sessionfinish: workers never share a
database. Parametrised ids must be the same in every worker (xdist refuses the run otherwise), so never derive
them from values that change between imports, such as times or random bytes.
"""

from __future__ import annotations

import asyncio
import os
import tomllib
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

import pytest
from pydantic_ai import models
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError
from typer import rich_utils

from personascore.general.backend import work
from personascore.general.backend.config import REPO_ROOT, Settings, get_settings
from personascore.general.backend.store import LocalFileStore, Store
from personascore.general.backend.store.projects import Product, Project
from personascore.general.backend.store.workspaces import Workspace
from personascore.ontology.backend.enums import MemberRole

# Pydantic AI refuses every request to a real model while this is False; its test models (FunctionModel, TestModel)
# still work. Set at import, before any test runs, so a test that forgets to fake the model fails instead of calling
# Vertex AI. llm_testing.FakeVertex lifts it only around its in-memory transport.
models.ALLOW_MODEL_REQUESTS = False

# Typer styles its output whenever GITHUB_ACTIONS or FORCE_COLOR is set, even when a test captures it, and the codes
# split the words a test looks for. Read plain output everywhere.
rich_utils.FORCE_TERMINAL = False

# Fixed ids are safe here: every test session has its own database, so no other run can see them.
USER_ID = "user_test"
WORKSPACE_ID = "workspace_test"
PROJECT_ID = "proj_test"

TEST_DB_PREFIX = "personascore_test_"
# A random part per session, so concurrent test runs (parallel workers, or another checkout on this machine) never
# share a database.
SESSION_DB = f"{TEST_DB_PREFIX}{uuid.uuid4().hex[:12]}"
_used: set[str] = set()  # databases this session touched, dropped at the end by pytest_sessionfinish


# Read once, before the `.env` file is switched off below: where MongoDB runs is the one thing the tests take from
# the developer's settings.
_MONGODB_URI = os.environ.get("PERSONASCORE_TEST_MONGODB_URI") or get_settings().mongodb_uri

# From here on, settings come from their defaults and what each test passes. A developer's `.env` must not change
# what the tests see: its AUTH_DEV_USER, for one, would sign every request in.
Settings.model_config["env_file"] = None
get_settings.cache_clear()


def _uri() -> str:
    """The MongoDB the tests use: PERSONASCORE_TEST_MONGODB_URI if set, else the app's own server."""
    return _MONGODB_URI


@asynccontextmanager
async def fresh_store(suffix: str = "") -> AsyncIterator[Store]:
    """A Store on this session's test database (plus `suffix`), with every collection emptied."""
    name = SESSION_DB + suffix
    _require_tag("record_store", "MongoDB")
    # A client of its own, closed when the block ends, rather than the app's shared per-loop client. tz_aware
    # matches the app's client. A 3 s server selection timeout turns "MongoDB is not running" into a quick failure
    # with the message below instead of pymongo's 30 s default wait.
    client = AsyncMongoClient(_uri(), tz_aware=True, serverSelectionTimeoutMS=3000)
    try:
        db = client[name]
        try:
            # Empty, don't drop: dropping and recreating collections costs the server open files (module docstring).
            for coll in await db.list_collection_names():
                await db[coll].delete_many({})
        except PyMongoError as e:
            # pytrace=False: the traceback adds nothing to "start MongoDB", so print only the instruction.
            pytest.fail(
                f"The tests need MongoDB at {_uri()} ({e.__class__.__name__}: {e}). Start it (see README, "
                "'Run locally') or set PERSONASCORE_TEST_MONGODB_URI.",
                pytrace=False,
            )
        _used.add(name)
        yield Store(db)
    finally:
        await client.close()


# The test taxonomy's levels (test-tags.toml), filled by pytest_configure; every test carries exactly one.
_LEVELS: set[str] = set()
# The test being set up or run, so helpers can check that it declares what it uses (pytest_runtest_setup).
_current: pytest.Item | None = None


def pytest_configure(config: pytest.Config) -> None:
    """Register every tag in test-tags.toml as a pytest marker.

    The registry is read here, not copied into pyproject.toml, so pytest, Vitest and pscore share one list. With
    --strict-markers (pyproject.toml), a mark the registry does not define fails the run. The app cannot import
    pscore (a separate project, absent from the deploy build), so this reads the file directly.
    """
    registry = tomllib.loads((REPO_ROOT / "test-tags.toml").read_text(encoding="utf-8"))
    for name, spec in registry["tags"].items():
        config.addinivalue_line("markers", f"{name}: {spec['description']}")
        if spec["dimension"] == "level":
            _LEVELS.add(name)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Refuse to run a test that does not carry exactly one level tag.

    It runs before `-m` deselects anything, so the whole suite is judged.
    """
    wrong = [
        f"{item.nodeid}: {', '.join(sorted(levels)) or 'no level'}"
        for item in items
        if len(levels := {m.name for m in item.iter_markers()} & _LEVELS) != 1
    ]
    if wrong:
        msg = "every test needs exactly one level tag (test-tags.toml):\n  " + "\n  ".join(wrong)
        raise pytest.UsageError(msg)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    """Remember the test being set up. tryfirst: before its fixtures, module-scoped ones included, are created."""
    global _current  # noqa: PLW0603 - pytest hooks have no other way to hand the item to fixture helpers
    _current = item


def _require_tag(tag: str, what: str) -> None:
    """Fail the current test unless it carries `tag`: it uses `what`, which the tag declares.

    Static checks see a test's own fixtures; this sees real use, such as a module fixture that a test reaches
    only through another fixture.
    """
    if _current is not None and _current.get_closest_marker(tag) is None:
        pytest.fail(f"{_current.nodeid} uses {what} but is not tagged {tag} (test-tags.toml)", pytrace=False)


# pluggy passes a hook only the arguments it names, so this one takes none of `session` and `exitstatus`.
def pytest_sessionfinish() -> None:
    """Drop every database this session used, so a finished run leaves nothing behind."""

    async def drop() -> None:
        client = AsyncMongoClient(_uri(), serverSelectionTimeoutMS=3000)
        try:
            for name in _used:
                # Only ever this session's own names, which all carry the test prefix; the guard makes that explicit
                # so a future change to `_used` can never drop a real database.
                if name.startswith(TEST_DB_PREFIX):
                    await client.drop_database(name)
        finally:
            await client.close()

    # A fresh loop of its own: the hook is synchronous and runs after every test's loop has closed.
    if _used:
        asyncio.run(drop())


@pytest.fixture(autouse=True)
def queue():
    """Queued tasks are held in memory and run only when a test asks (`await queue.run()`)."""
    # Autouse, so every test runs against this in-memory queue rather than the one the settings name.
    q = work.MemoryQueue()
    work.set_queue(q)
    yield q
    work.set_queue(None)


# The standard gate exercises the new clone default and the existing hosted backend.
# Each dedicated parity job supplies a single backend, including service-free SQLite runs.
@pytest.fixture(params=os.environ.get("PSCORE_TEST_RECORD_STORE_BACKEND", "filesystem,mongodb").split(","))
def installation_environment(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[dict[str, str]]:
    """Choose an isolated installation for the backend matrix and for subprocesses.

    Each SQL test gets its own file or PostgreSQL schema. MongoDB store tests reuse the session
    database with cleared collections, while subprocess tests get an independent database name.
    """
    backend = request.param
    if backend == "filesystem":
        yield {"RECORD_STORE_BACKEND": backend, "RECORD_STORE_ROOT": str(tmp_path / "records")}
    elif backend == "sqlite":
        yield {"RECORD_STORE_BACKEND": backend, "SQLITE_PATH": str(tmp_path / "records.sqlite3")}
    elif backend == "mongodb":
        # Subprocesses get an isolated database; the ordinary store fixture empties its reusable session DB.
        name = SESSION_DB if "store" in request.fixturenames else f"{SESSION_DB}_{uuid.uuid4().hex[:8]}"
        _used.add(name)
        yield {"RECORD_STORE_BACKEND": backend, "MONGODB_URI": _uri(), "MONGODB_DB": name}
    elif backend == "postgresql":
        import psycopg
        from psycopg import sql

        # Create a fresh schema inside the test server and drop only that schema on teardown.
        dsn = os.environ.get("PSCORE_TEST_POSTGRESQL_URL")
        if not dsn:
            pytest.fail("PostgreSQL parity requires PSCORE_TEST_POSTGRESQL_URL.", pytrace=False)
        schema = f"{SESSION_DB}_{uuid.uuid4().hex[:8]}"
        with psycopg.connect(dsn, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            try:
                # libpq requires percent encoding for spaces in the per-connection search_path option.
                url = urlsplit(dsn)
                parameters = dict(parse_qsl(url.query))
                parameters["options"] = f"{parameters.get('options', '')} -c search_path={schema}".strip()
                yield {
                    "RECORD_STORE_BACKEND": backend,
                    "POSTGRESQL_URL": urlunsplit(url._replace(query=urlencode(parameters, quote_via=quote))),
                }
            finally:
                connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
    else:
        pytest.fail(f"Unknown PSCORE_TEST_RECORD_STORE_BACKEND: {backend}", pytrace=False)


@pytest.fixture
async def store(installation_environment, monkeypatch) -> AsyncIterator[Store]:
    """Exercise the same repository and route tests against the selected isolated backend."""
    _require_tag("record_store", "the storage fixture")
    for key, value in installation_environment.items():
        monkeypatch.setenv(key, value)
    # Make factory opens and fixture-injected Store objects agree on the test installation.
    get_settings.cache_clear()
    try:
        if installation_environment["RECORD_STORE_BACKEND"] == "mongodb":
            async with fresh_store() as s:
                yield s
        else:
            yield Store()
    finally:
        get_settings.cache_clear()


@pytest.fixture
def files(tmp_path) -> LocalFileStore:
    """A file store in the test's own temporary folder, so tests never share stored files."""
    return LocalFileStore(tmp_path / "files")


@pytest.fixture
async def workspace(store: Store) -> Workspace:
    """A workspace with the test user as its owner."""
    workspace = await store.workspaces.insert(Workspace(id=WORKSPACE_ID, name="Test workspace", created_by=USER_ID))
    await store.memberships.add(workspace.id, USER_ID, MemberRole.owner)
    return workspace


@pytest.fixture
async def project(store: Store, workspace: Workspace) -> Project:
    """A project in the test workspace, reachable by the test user."""
    project = Project(
        id=PROJECT_ID,
        workspace_id=workspace.id,
        name="Acme onboarding",
        product=Product(url="https://acme.example", description="Onboarding software for small teams."),
        created_by=USER_ID,
    )
    return await store.projects.insert(project.scope.workspace, project)
