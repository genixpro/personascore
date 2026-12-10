# pyright: strict
"""The sites API: a stored capture's PDF, for the member of its project who wants to see what was graded.

The module owns its router; `personascore.general.backend.api.app` only mounts it.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response

from personascore.general.backend.store import FileStore, Store, get_files
from personascore.general.backend.store.projects import Project
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.scope import load_project

router = APIRouter(prefix="/api/projects/{project_id}/scoring-evidence", tags=["scoring evidence"])

NOT_FOUND_CAPTURE = "That capture was not found."


@router.get(
    "/{evidence_id}/pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "The capture's frames, one per PDF page."}},
)
async def download_scoring_evidence(
    evidence_id: str,
    project: Project = Depends(load_project),
    store: Store = Depends(get_store),
    files: FileStore = Depends(get_files),
) -> Response:
    """The capture's PDF. 404 if the project has no such capture, or the capture has no PDF."""
    # Looked up in the project's scope, and the file's path comes from the stored record, never from the request:
    # a caller cannot name a path, so cannot reach another tenant's file.
    capture = await store.scoring_evidence.get(project.scope, evidence_id)
    if capture is None or capture.pdf_path is None:
        raise HTTPException(404, NOT_FOUND_CAPTURE)
    return Response(
        content=await files.get_bytes(capture.pdf_path),
        media_type="application/pdf",
        headers={
            # A capture never changes once taken, but it is one tenant's: the browser may keep it, a proxy may not.
            "Cache-Control": "private, max-age=3600",
            "Content-Disposition": f'inline; filename="{capture.id}.pdf"',
        },
    )
