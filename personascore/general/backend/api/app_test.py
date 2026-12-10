"""The web service's assembly (app.py): what create_app serves and what start-up and shut-down do.

The settings, the store and the database clients are faked, so no test here opens MongoDB or the network; requests
go through httpx's ASGITransport into the app in memory.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from personascore.general.backend import work
from personascore.general.backend.api import app as app_module
from personascore.general.backend.config import Settings


def _build(monkeypatch: pytest.MonkeyPatch, static: Path, **settings: Any) -> FastAPI:
    """create_app with its settings replaced: the web app build in `static`, plus any other `settings`."""
    monkeypatch.setattr(app_module, "get_settings", lambda: Settings(static_dir=str(static), **settings))
    return app_module.create_app()


def _web_build(root: Path) -> Path:
    """A minimal built web app, as `pscore build` lays it out: index.html, a hashed asset and a top-level file."""
    root.mkdir(parents=True)
    (root / "index.html").write_text("<html>the app</html>")
    (root / "assets").mkdir()
    (root / "assets" / "main-abc123.js").write_text("console.log('app')")
    (root / "robots.txt").write_text("User-agent: *")
    return root


async def _get(app: FastAPI, path: str, **headers: str) -> httpx.Response:
    """GET `path` from the app in memory, without its lifespan (no database is touched)."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(path, headers=headers)


@pytest.mark.component
async def test_deep_links_into_the_web_app_get_index_html_uncached(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """A client-side route such as /p/x is answered with index.html and `no-cache`, so a deploy is picked up."""
    app = _build(monkeypatch, _web_build(tmp_path / "dist"))
    r = await _get(app, "/p/proj_x/personas")
    assert (r.status_code, r.text) == (200, "<html>the app</html>"), (
        f"a deep link must serve index.html; got {r.status_code} {r.text[:80]!r}"
    )
    assert r.headers.get("cache-control") == "no-cache", (
        f"index.html must be revalidated on every load; got cache-control {r.headers.get('cache-control')!r}"
    )


@pytest.mark.component
async def test_files_in_the_build_are_served_as_themselves(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Hashed assets (under /assets) and top-level files such as robots.txt are served from the build."""
    app = _build(monkeypatch, _web_build(tmp_path / "dist"))
    asset = await _get(app, "/assets/main-abc123.js")
    robots = await _get(app, "/robots.txt")
    assert (asset.status_code, asset.text) == (200, "console.log('app')"), (
        f"/assets must serve the hashed bundle; got {asset.status_code} {asset.text[:80]!r}"
    )
    assert (robots.status_code, robots.text) == (200, "User-agent: *"), (
        f"a top-level build file must be served as itself; got {robots.status_code} {robots.text[:80]!r}"
    )


@pytest.mark.component
async def test_an_unknown_api_path_stays_a_json_404(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """/api/<unknown> must not fall through to the web app's HTML with a 200, which would confuse API clients."""
    app = _build(monkeypatch, _web_build(tmp_path / "dist"))
    r = await _get(app, "/api/no-such-route")
    assert r.status_code == 404, f"an unknown API path must be a 404; got {r.status_code} {r.text[:80]!r}"
    assert r.json() == {"detail": "Not found."}, f"the 404 must be JSON, not the web app; got {r.text[:80]!r}"


@pytest.mark.component
async def test_a_path_escaping_the_build_folder_gets_index_html_not_the_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """A path that resolves outside the build (`../secret`) never reads that file; the web app is served instead."""
    (tmp_path / "secret.env").write_text("TOKEN=do-not-serve")
    app = _build(monkeypatch, _web_build(tmp_path / "dist"))
    # Percent-encoded dots, because httpx (like browsers) collapses literal `..` segments before sending.
    r = await _get(app, "/%2E%2E/secret.env")
    assert "do-not-serve" not in r.text, f"a file outside the build was served: {r.text[:80]!r}"
    assert r.text == "<html>the app</html>", f"expected index.html for a path outside the build; got {r.text[:80]!r}"


@pytest.mark.component
async def test_without_a_build_the_process_serves_only_the_api(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """With no index.html (development, where Vite serves the web app) there is no catch-all route."""
    app = _build(monkeypatch, tmp_path / "no-build")
    r = await _get(app, "/p/proj_x")
    assert r.status_code == 404, f"without a build, a web app path must be a 404; got {r.status_code}"
    health = await _get(app, "/api/health")
    assert health.status_code == 200, f"the API must still be served without a build; got {health.status_code}"


@pytest.mark.component
async def test_cross_origin_reads_are_allowed_only_for_the_configured_origins(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """CORS answers a listed origin's GET preflight, with the stream's two headers, and not any other origin."""
    app = _build(monkeypatch, tmp_path / "no-build", cors_origins=["https://app.example.com"])

    async def preflight(origin: str) -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.options(
                "/api/health",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "authorization,last-event-id",
                },
            )

    allowed = await preflight("https://app.example.com")
    assert allowed.headers.get("access-control-allow-origin") == "https://app.example.com", (
        f"a listed origin must be allowed; got headers {dict(allowed.headers)}"
    )
    assert allowed.headers.get("access-control-max-age") == "3600", "the preflight must be cacheable for an hour"
    other = await preflight("https://evil.example.com")
    assert "access-control-allow-origin" not in other.headers, (
        f"an unlisted origin must not be allowed; got headers {dict(other.headers)}"
    )


@pytest.mark.component
async def test_with_no_cors_origins_no_cross_origin_headers_are_sent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """An empty origin list adds no CORS middleware at all, so no origin is ever allowed."""
    app = _build(monkeypatch, tmp_path / "no-build", cors_origins=[])
    r = await _get(app, "/api/health", Origin="https://app.personascore.example")
    assert "access-control-allow-origin" not in r.headers, f"no origin may be allowed; got {dict(r.headers)}"


class _Lifecycle:
    """Records what start-up and shut-down did, standing in for the store, the hub and the database clients."""

    def __init__(self, *, indexes_fail: bool = False) -> None:
        self.calls: list[str] = []
        self.indexes_fail = indexes_fail

    def install(self, monkeypatch: pytest.MonkeyPatch, app: FastAPI) -> None:
        """Replace app.py's Store, close_clients, local sweeper and the app's hub with recorders."""
        life = self

        class _Store:
            async def ensure_indexes(self) -> None:
                life.calls.append("ensure_indexes")
                if life.indexes_fail:
                    raise ConnectionError("database unreachable")

        class _Hub:
            async def stop(self) -> None:
                life.calls.append("hub.stop")

        async def close_clients() -> None:
            life.calls.append("close_clients")

        async def local_sweeper() -> None:
            life.calls.append("sweeper.start")
            try:
                await asyncio.Event().wait()  # runs until cancelled, as the real one does
            finally:
                life.calls.append("sweeper.stopped")

        monkeypatch.setattr(app_module, "Store", _Store)
        monkeypatch.setattr(app_module, "close_clients", close_clients)
        monkeypatch.setattr(app_module, "local_sweeper", local_sweeper)
        app.state.hub = _Hub()


@pytest.mark.unit
async def test_the_local_queue_gets_a_sweeper_that_stops_before_the_clients_close(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """With the local queue a sweeper runs while the server is up, and shut-down stops it before closing clients."""
    app = _build(monkeypatch, tmp_path / "no-build")
    life = _Lifecycle()
    life.install(monkeypatch, app)
    work.set_queue(work.LocalQueue())  # the autouse `queue` fixture puts the memory queue back afterwards
    async with app_module.lifespan(app):
        await asyncio.sleep(0)  # let the sweeper task take its first step
        assert life.calls == ["ensure_indexes", "sweeper.start"], f"unexpected start-up: {life.calls}"
    assert life.calls[2:] == ["sweeper.stopped", "hub.stop", "close_clients"], (
        f"shut-down must stop the sweeper, then the hub, then the clients; got {life.calls[2:]}"
    )


@pytest.mark.unit
async def test_other_queues_get_no_sweeper(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Queues that survive the process (Cloud Tasks; the tests' memory queue) need no in-process sweeper."""
    app = _build(monkeypatch, tmp_path / "no-build")
    life = _Lifecycle()
    life.install(monkeypatch, app)
    async with app_module.lifespan(app):
        await asyncio.sleep(0)
    assert life.calls == ["ensure_indexes", "hub.stop", "close_clients"], (
        f"with the memory queue no sweeper may start; got {life.calls}"
    )


@pytest.mark.unit
async def test_the_server_still_starts_when_indexes_cannot_be_ensured(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """A database that is briefly unreachable at start-up is logged, not fatal, so /api/health still answers."""
    app = _build(monkeypatch, tmp_path / "no-build")
    life = _Lifecycle(indexes_fail=True)
    life.install(monkeypatch, app)
    with caplog.at_level(logging.ERROR, logger=app_module.__name__):
        async with app_module.lifespan(app):
            pass
    assert "could not ensure database indexes" in caplog.text, f"the failure must be logged; got {caplog.text!r}"
    assert life.calls[-2:] == ["hub.stop", "close_clients"], f"shut-down must still run; got {life.calls}"


@pytest.mark.component
async def test_cloud_startup_leaves_database_preparation_to_the_release(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Scaling the API must never run release-time database writes."""
    app = _build(monkeypatch, tmp_path / "no-build", mcp_origin="https://app.example", env="cloud")
    life = _Lifecycle()
    life.install(monkeypatch, app)
    async with app_module.lifespan(app):
        assert life.calls == [], f"cloud startup unexpectedly performed {life.calls}"


@pytest.mark.component
@pytest.mark.parametrize(("available", "expected"), [(False, 503), (True, 200)])
async def test_startup_probe_tracks_database_connectivity(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, available: bool, expected: int
):
    """The platform may send traffic only after the database accepts a command."""
    from personascore.general.backend.api import routes

    async def ping() -> bool:
        return available

    monkeypatch.setattr(routes, "database_ready", ping)
    response = await _get(_build(monkeypatch, tmp_path / "no-build"), "/api/ready")
    assert response.status_code == expected, response.text
