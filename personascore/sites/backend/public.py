# pyright: strict
"""Version-one sites operations available to customer integrations."""

from fastapi import APIRouter, Depends, Response

from personascore.general.backend.api.public_contract import ERROR_RESPONSES, PublicRoute, require
from personascore.general.backend.store import FileStore, Store, get_files
from personascore.general.backend.store.projects import Project
from personascore.general.backend.tenancy.api_keys import key_project
from personascore.general.backend.tenancy.auth import get_store
from personascore.sites.backend import routes

router = APIRouter(prefix="/api/v1", tags=["sites"], responses=ERROR_RESPONSES, route_class=PublicRoute)


@router.get(
    "/projects/{project_id}/captures/{capture_id}/pdf",
    operation_id="capture_pdf",
    dependencies=[Depends(require("read"))],
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def capture_pdf(
    capture_id: str,
    project: Project = Depends(key_project),
    store: Store = Depends(get_store),
    files: FileStore = Depends(get_files),
) -> Response:
    """Download the PDF evidence captured for a run. Requires read permission."""
    return await routes.capture_pdf(capture_id=capture_id, project=project, store=store, files=files)
