# pyright: strict
"""The web service: the JSON API under /api, and the built React app for everything else.

`app` is the ASGI application uvicorn serves (locally through `pscore dev`, in the cloud on Cloud Run). One process
serves both the API and the web app, so the browser talks to a single origin, except for the live event stream,
which may come straight from the Cloud Run address (see `events_origin` in config.py).

This file is wiring: each module owns its router and this only mounts them.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import aiofiles.os
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import RequestResponseEndpoint

from personascore.general.backend import work
from personascore.general.backend.api import developers, mcp_server
from personascore.general.backend.api.events import router as events_router
from personascore.general.backend.api.routes import router as general_router
from personascore.general.backend.api.terminal_resources import router as terminal_resources
from personascore.general.backend.billing.judge_routes import router as judges_router
from personascore.general.backend.billing.routes import router as billing_router
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.events.hub import EventHub
from personascore.general.backend.store import Store, close_clients
from personascore.general.backend.store.teams import TeamError
from personascore.general.backend.store.wallet import BillingConflictError
from personascore.general.backend.tenancy.agent_access import BROWSER_COOKIE
from personascore.general.backend.tenancy.api_keys import router as api_keys_router
from personascore.general.backend.tenancy.auth import HUMAN_COOKIE
from personascore.general.backend.tenancy.cli_login import router as cli_login_router
from personascore.general.backend.tenancy.installation_auth import router as installation_auth_router
from personascore.improvements.backend.routes import router as improvements_router
from personascore.personas.backend.committee_routes import router as committees_router
from personascore.personas.backend.directory import router as directory_router
from personascore.personas.backend.editorial import seed_directory
from personascore.personas.backend.routes import router as personas_router
from personascore.scorecards.backend import portraits as persona_portraits
from personascore.scorecards.backend.routes import router as scorecards_router
from personascore.sites.backend.document_routes import document_router
from personascore.sites.backend.routes import router as sites_router
from personascore.workspace.backend.routes import router as workspace_router
from personascore.workspace.backend.team import router as team_router

log = logging.getLogger(__name__)

# The local queue runs tasks in this process, so the API installs the portrait judge too (scorecards/backend/portraits.py).
TASK_MODULES = (persona_portraits,)

# How often the local queue's stand-in for Cloud Scheduler runs the registered sweepers.
LOCAL_SWEEP_SECONDS = 300


async def local_sweeper() -> None:
    """Run the registered sweepers on a timer, for the local queue.

    With the local queue, tasks die with this process; in the cloud Cloud Scheduler triggers the sweep instead. A
    failing sweeper is logged by `run_sweepers` and the loop carries on.
    """
    while True:
        await asyncio.sleep(LOCAL_SWEEP_SECONDS)
        await work.run_sweepers()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Start-up and shut-down work for one server process (FastAPI's lifespan protocol).

    Everything before `yield` runs once before the first request, everything after it once at shutdown.
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    # Hosted MongoDB releases install indexes before promotion. New installations initialize on first use.
    settings = get_settings()
    if settings.runtime_environment == "local" or settings.selected_record_store_backend != "mongodb":
        store = Store()
        await store.ensure_indexes()
        await seed_directory(store)
    sweeper = (
        asyncio.create_task(local_sweeper(), name="local-sweep") if isinstance(work.get_queue(), work.LocalQueue) else None
    )
    async with app.state.agent_manager.run():
        yield
    # Shut down in reverse: stop the background loops that use the database before closing its clients, so none of
    # them fails on a closed client mid-shutdown.
    if sweeper is not None:
        sweeper.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sweeper
    await app.state.hub.stop()
    await close_clients()


def _browser_refusal(request: Request, settings: Settings) -> Response | None:
    """Protect shared identities and session cookies before routing the request."""
    shared = settings.selected_auth_mode == "shared_identity" and (settings.auth_mode or settings.deployment_preset)
    if shared and not settings.auth_allow_private_network:
        loopback = {"127.0.0.1", "::1", "localhost"}
        if not request.client or request.client.host not in loopback or request.url.hostname not in loopback:
            return JSONResponse({"detail": "Shared local access requires loopback."}, status_code=403)
    if (shared or request.cookies.get(HUMAN_COOKIE) or request.url.path.startswith("/api/auth/")) and request.method not in {
        "GET",
        "HEAD",
        "OPTIONS",
    }:
        origin = request.headers.get("origin")
        if origin and origin not in {str(request.base_url).rstrip("/"), settings.resolved_public_origin}:
            return JSONResponse({"detail": "Cross-origin browser request refused."}, status_code=403)
    return None


def _browser_sessions(app: FastAPI, settings: Settings) -> None:
    """Apply browser session restrictions ahead of the route dependencies."""

    @app.middleware("http")
    async def no_browser_cache(request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Do not let cached delegated responses survive the session that authorized them."""
        if refusal := _browser_refusal(request, settings):
            return refusal
        response = await call_next(request)
        if request.cookies.get(BROWSER_COOKIE, "").startswith("psb.") or request.cookies.get(HUMAN_COOKIE):
            response.headers["Cache-Control"] = "no-store"
        return response


def create_app() -> FastAPI:
    """Build the FastAPI app: middleware, the event hub, the API routers and, if a build exists, the web app."""
    # The interactive docs and the schema sit under /api so the web app's catch-all route below never shadows them.
    # The same OpenAPI schema is what api/typescript.py (`pscore generate api-types`) turns into the web app's types.
    app = FastAPI(title="Persona Score", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    settings = get_settings()
    # Cross-origin calls exist only for the live event stream, which the browser may open on the Cloud Run address
    # because Firebase Hosting buffers streamed responses (config.py). Hence GET only, and only the two headers that
    # stream sends: the bearer token and the Last-Event-ID it resumes from (frontend/backend_api/live.ts).
    # max_age caches the preflight for an hour so each reconnect does not pay for one.
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET"],
            allow_headers=["Authorization", "Last-Event-ID"],
            max_age=3600,
        )
    app.state.hub = EventHub(lambda: Store().events, mode=settings.events_mode)

    _browser_sessions(app, settings)

    @app.exception_handler(TeamError)
    async def team_error(_request: Request, error: TeamError) -> JSONResponse:
        """Return membership refusals without exposing database details."""
        return JSONResponse({"detail": str(error)}, status_code=error.status)

    @app.exception_handler(BillingConflictError)
    async def billing_conflict(_request: Request, error: BillingConflictError) -> JSONResponse:
        """A stale quote or insufficient balance is actionable by the caller."""
        return JSONResponse({"detail": str(error)}, status_code=409)

    mcp_server.register(app, settings, Store)
    developers.register(app)
    app.include_router(terminal_resources)
    app.include_router(cli_login_router)
    app.include_router(api_keys_router)
    app.include_router(billing_router)
    app.include_router(judges_router)

    if settings.selected_auth_mode == "oidc":
        from personascore.general.backend.tenancy.oidc import configure_oidc  # noqa: PLC0415 -- optional sign-in

        configure_oidc(app, settings)
    app.include_router(installation_auth_router)
    app.include_router(general_router)
    # Browser resources retain their Firebase identity boundary.
    app.include_router(events_router)
    app.include_router(team_router)
    app.include_router(workspace_router)
    app.include_router(personas_router)
    app.include_router(committees_router)
    app.include_router(directory_router)
    app.include_router(sites_router)
    app.include_router(document_router(public=False))
    app.include_router(scorecards_router)
    app.include_router(improvements_router)

    # Serve the built React app only when a build exists (`pscore build` writes dist/). Without one, as in most
    # development, the Vite dev server serves the web app and this process is the API alone.
    static = Path(settings.static_dir)
    static_root = static.resolve()  # resolved once here, not on every request inside the async handler
    if (static / "index.html").exists():
        if (static / "assets").exists():
            app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        # Registered last, so every API route above takes precedence over this catch-all.
        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str) -> FileResponse:  # pyright: ignore[reportUnusedFunction]  # registered by the decorator
            """Serve a file from the build if one matches, otherwise index.html so client-side routes deep-link."""
            # An unknown /api path must stay a JSON 404, not return the web app's HTML with a 200.
            if path.startswith("api/"):
                raise HTTPException(404, "Not found.")
            # Resolve and require the build folder among the parents, so a path like `../../.env` can't read files
            # outside the build.
            candidate = (static / path).resolve()
            if path and await aiofiles.os.path.isfile(candidate) and static_root in candidate.parents:
                return FileResponse(candidate)
            # no-cache on index.html: it names the current hashed asset files, so a browser must revalidate it to
            # pick up a new deploy. The hashed assets themselves can be cached freely.
            headers = {"Cache-Control": "no-cache"}
            if path.rstrip("/") in {"agent-consent", "cli-login"}:
                # An external client must display consent at our origin, without framing it or receiving its ticket.
                headers.update({"Content-Security-Policy": "frame-ancestors 'none'", "Referrer-Policy": "no-referrer"})
            return FileResponse(static / "index.html", headers=headers)

    return app


# Uvicorn configures this logger before importing the ASGI module. Cloud timestamps separate
# interpreter/import time from route construction, lifespan startup and the first successful probe.
logging.getLogger("uvicorn.error").info("API imports complete")
app = create_app()
logging.getLogger("uvicorn.error").info("API routes ready")
