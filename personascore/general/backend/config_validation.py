# pyright: strict
"""Check configuration requirements for service roles without connecting to providers."""

from personascore.general.backend.config import Settings
from personascore.general.backend.store.connection import document_database


def requirements(settings: Settings, role: str) -> list[str]:
    """Return missing or invalid operator settings for the selected service role."""
    issues: list[str] = []
    if settings.selected_record_store_backend == "postgresql":
        try:
            document_database(settings)
        except ValueError as error:
            issues.append(str(error))
    if role in {"installation", "api"}:
        issues.extend(_api_requirements(settings))
    if role in {"installation", "worker"}:
        issues.extend(_worker_requirements(settings))
    return issues


def _api_requirements(settings: Settings) -> list[str]:
    issues: list[str] = []
    try:
        _ = settings.resolved_public_origin
    except ValueError as error:
        issues.append(str(error))
    # Use the same OIDC check as the API's middleware setup.
    if settings.selected_auth_mode == "oidc" and (issue := settings.oidc_issue(settings.public_origin)):
        issues.append(issue)
    if (
        settings.selected_auth_mode == "firebase"
        and settings.runtime_environment == "cloud"
        and not (settings.gcp_project and settings.firebase_api_key and settings.firebase_auth_domain)
    ):
        issues.append("Hosted Firebase sign-in needs GCP_PROJECT, FIREBASE_API_KEY and FIREBASE_AUTH_DOMAIN.")
    if settings.task_queue_backend == "cloud_tasks" and not settings.gcp_project:
        issues.append("Cloud Tasks needs GCP_PROJECT.")
    return issues


def _worker_requirements(settings: Settings) -> list[str]:
    issues: list[str] = []
    if settings.runtime_environment == "cloud" and not (settings.capture_origin or settings.capture_private_origin):
        issues.append("Cloud URL capture needs CAPTURE_ORIGIN or CAPTURE_PRIVATE_ORIGIN.")
    if settings.capture_private_origin and len(settings.capture_shared_secret) < 32:
        issues.append("Private capture needs CAPTURE_SHARED_SECRET of at least 32 characters.")
    return issues
