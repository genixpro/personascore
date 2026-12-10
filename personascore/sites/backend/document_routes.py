# pyright: strict
"""Document transfer and preparation operations shared by the signed-in app and customer API."""

from collections.abc import AsyncIterator
from urllib.parse import quote
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.routing import APIRoute

from personascore.general.backend.api.public_contract import ERROR_RESPONSES, PublicRoute, require
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import FileStore, Store, get_files
from personascore.general.backend.store.files import GcsFileStore, LocalFileStore
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.uploads import Upload
from personascore.general.backend.tenancy.api_keys import key_project
from personascore.general.backend.tenancy.auth import get_store
from personascore.general.backend.tenancy.scope import load_project
from personascore.general.backend.work import enqueue
from personascore.ontology.backend.scope import ProjectScope
from personascore.sites.backend.document_intake import (
    TASK,
    DocumentHandoff,
    DocumentStatus,
    UploadSession,
    UploadSpec,
    issue_upload,
    lookup,
    object_path,
    quarantine,
)


def document_router(*, public: bool) -> APIRouter:
    """Install the same operations with the appropriate tenant and grant checks."""
    prefix = "/api/v1" if public else "/api"
    router = APIRouter(
        prefix=prefix + "/projects/{project_id}/documents",
        tags=["documents"],
        route_class=PublicRoute if public else APIRoute,
        responses=ERROR_RESPONSES if public else None,
    )
    project_dep = Depends(key_project if public else load_project)
    write = [Depends(require("run"))] if public else []
    read = [Depends(require("read"))] if public else []

    @router.post("", dependencies=[*write, Depends(_available)], operation_id="begin_document_upload")
    async def begin(
        *,
        body: UploadSpec,
        request: Request,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        staging: FileStore = Depends(quarantine),
        request_id: UUID | None = Header(default=None, alias="Idempotency-Key"),
    ) -> UploadSession:
        """Reserve one document and return its transfer destination."""
        return await issue_upload(body, project.scope, store, staging, request.headers.get("origin"), request_id=request_id)

    @router.post("/handoff", dependencies=[*write, Depends(_available)], operation_id="request_document_handoff")
    async def handoff(
        request_id: UUID = Header(alias="Idempotency-Key"), project: Project = project_dep, store: Store = Depends(get_store)
    ) -> DocumentHandoff:
        """Let a connected agent request a human upload when it has no access to the file."""
        return await _handoff(request_id, project, store)

    @router.post("/{upload_id}/transfer", dependencies=write, operation_id="resume_document_upload")
    async def resume(
        *,
        upload_id: str,
        body: UploadSpec,
        request: Request,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        staging: FileStore = Depends(quarantine),
    ) -> UploadSession:
        """Reissue a transfer only for the exact file committed by the original reservation."""
        return await _resume(upload_id, body, request, project, store, staging=staging)

    @router.put("/{upload_id}/content", dependencies=write, operation_id="transfer_document", status_code=204)
    async def transfer(
        upload_id: str,
        request: Request,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        staging: FileStore = Depends(quarantine),
    ) -> Response:
        """Stream into a bounded local reservation when direct cloud transfer is unavailable."""
        await _transfer(upload_id, request, project, store, staging)
        return Response(status_code=204)

    @router.post("/{upload_id}/complete", dependencies=write, operation_id="complete_document_upload")
    async def complete(
        upload_id: str,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        staging: FileStore = Depends(quarantine),
    ) -> DocumentStatus:
        """Finish transfer and queue preparation. Repeated calls return the same version."""
        await queue_preparation(upload_id, project.scope, store, staging)
        return await status(upload_id, project, store)

    @router.get("/{upload_id}", dependencies=read, operation_id="get_document")
    async def status(upload_id: str, project: Project = project_dep, store: Store = Depends(get_store)) -> DocumentStatus:
        """Read the original name and preparation status of one version."""
        return DocumentStatus.model_validate(await lookup(project.scope, upload_id, store), from_attributes=True)

    @router.get(
        "/{upload_id}/original", dependencies=read, operation_id="download_document_original", response_class=Response
    )
    async def original(
        upload_id: str,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        files: FileStore = Depends(get_files),
    ) -> Response:
        """Download a scanned native original as an attachment."""
        row = await lookup(project.scope, upload_id, store)
        capture = await store.captures.get(project.scope, row.id) if row.state == "ready" else None
        if not capture or not capture.original_path:
            raise HTTPException(404, "The original is unavailable.")
        return Response(
            await files.get_bytes(capture.original_path),
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row.filename, safe=""),
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/{upload_id}/cover", dependencies=read, operation_id="document_cover", response_class=Response)
    async def cover(
        upload_id: str,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        files: FileStore = Depends(get_files),
    ) -> Response:
        """Fetch the prepared first-page preview without transferring the full PDF."""
        capture = await store.captures.get(project.scope, upload_id)
        if not capture or not capture.original_path or not capture.cover_path:
            raise HTTPException(404, "The cover is unavailable.")
        return Response(
            await files.get_bytes(capture.cover_path),
            media_type="image/webp",
            headers={"Cache-Control": "private, max-age=3600"},
        )

    return router


async def _transfer(upload_id: str, request: Request, project: Project, store: Store, staging: FileStore) -> None:
    """Stream the local transfer atomically and enforce the size bound during receipt."""
    row = await lookup(project.scope, upload_id, store)
    if not isinstance(staging, LocalFileStore) or row.state != "waiting":
        raise HTTPException(409, "This transfer is closed.")

    async def chunks() -> AsyncIterator[bytes]:
        count = 0
        # Bound every chunk before it reaches local storage.
        async for chunk in request.stream():
            count += len(chunk)
            if count > row.size:
                raise HTTPException(413, "File exceeds its reserved size.")
            yield chunk
        if count != row.size:
            raise HTTPException(422, "Upload is incomplete.")

    await staging.put_stream(object_path(project.scope, row.id), chunks())


async def queue_preparation(
    upload_id: str, scope: ProjectScope, store: Store, staging: FileStore, *, expected_generation: str | None = None
) -> None:
    """Validate a finalized object before queuing work from the browser, CLI, or Eventarc."""
    row = await lookup(scope, upload_id, store)
    if row.state == "waiting":
        path = object_path(scope, row.id)
        if not await staging.exists(path) or await staging.size(path) != row.size:
            raise HTTPException(409, "The document has not finished uploading.")
        # Disregard stale notifications for a different object generation.
        generation = await staging.generation(path) if isinstance(staging, GcsFileStore) else None
        if expected_generation and generation != expected_generation:
            return
        await store.uploads.preparing(scope, row.id, generation)
    if row.state in ("waiting", "preparing"):
        await enqueue(TASK, {**scope.filter(), "upload_id": row.id}, dedupe=row.id)


async def _handoff(request_id: UUID, project: Project, store: Store) -> DocumentHandoff:
    scope = project.scope
    uid = "cap_" + uuid5(NAMESPACE_URL, f"handoff/{scope.org_id}/{scope.project_id}/{request_id}").hex[:16]
    async with store.leases.hold(f"document-quota:{scope.org_id}") as held:
        if held is None or (not await store.uploads.get(scope, uid) and await store.uploads.recent(scope) >= 100):
            raise HTTPException(429, "Document intake is at capacity.")
        await store.uploads.insert_once(
            scope, Upload(id=uid, org_id=scope.org_id, project_id=scope.project_id, filename="", size=0, sha256="")
        )
    return DocumentHandoff(id=uid, browser_url=f"{get_settings().agent_origin}/p/{project.id}/scorecards?upload={uid}")


async def _resume(
    upload_id: str, body: UploadSpec, request: Request, project: Project, store: Store, *, staging: FileStore
) -> UploadSession:
    row = await lookup(project.scope, upload_id, store)
    if row.state == "waiting" and not row.sha256:
        await store.uploads.bind_file(project.scope, row.id, body.filename, body.size, body.sha256)
        row = await lookup(project.scope, upload_id, store)
    if row.state != "waiting" or (row.sha256, row.size, row.filename) != (body.sha256, body.size, body.filename):
        raise HTTPException(409, "Choose the original file for this transfer.")
    url = await staging.begin_upload(
        object_path(project.scope, row.id), "application/octet-stream", row.size, request.headers.get("origin")
    )
    return UploadSession(id=row.id, upload_url=url)


def _available(settings: Settings = Depends(get_settings)) -> None:
    """Refuse new cloud reservations until both the scanner and staging bucket are configured."""
    if settings.env == "cloud" and (not settings.document_origin or not settings.quarantine_bucket):
        raise HTTPException(503, "Document intake is unavailable.")
