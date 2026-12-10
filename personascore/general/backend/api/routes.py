# pyright: strict
"""The routes that belong to no module: a health check and the web app's start-up config."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from personascore.general.backend.api.schemas import ConfigOut, FirebaseConfig
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.llm.features import feature_issues
from personascore.general.backend.store.store import database_ready
from personascore.general.backend.tenancy.agent_access import BROWSER_COOKIE

router = APIRouter(prefix="/api", tags=["general"])


@router.get("/health", include_in_schema=False)
async def health() -> dict[str, str]:
    """Answers as soon as the process serves requests; touches nothing else, so a database outage does not fail it."""
    return {"status": "ok"}


@router.get("/ready", include_in_schema=False)
async def ready() -> dict[str, str]:
    """Cloud Run admits traffic once Atlas can answer through this instance's pooled client."""
    if not await database_ready():
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {"status": "ready"}


@router.get("/config", response_model=ConfigOut)
async def config(request: Request, response: Response, settings: Settings = Depends(get_settings)) -> ConfigOut:
    """What the web app needs before sign-in: the Firebase config, and the event origin. No token."""
    agent_session = request.cookies.get(BROWSER_COOKIE, "").startswith("psb.")
    if agent_session:
        response.headers["Cache-Control"] = "no-store"
    return ConfigOut(
        auth_mode=settings.selected_auth_mode,
        billing_mode=settings.billing_mode,
        features={name: issue is None for name, issue in feature_issues(settings).items()},
        document_scoring=bool(
            settings.document_origin or (settings.runtime_environment == "local" and settings.local_document_port)
        ),
        agent_session=agent_session,
        firebase=FirebaseConfig(
            api_key=settings.firebase_api_key,
            auth_domain=settings.firebase_auth_domain,
            # The Firebase project is the Google Cloud project: the API verifies tokens against the same id.
            project_id=settings.gcp_project,
            app_id=settings.firebase_app_id,
        ),
        # Only ever sent from a local process: the same two conditions `current_user` requires to honour it.
        auth_dev_user=settings.shared_email,
        events_origin=settings.events_origin,
    )
