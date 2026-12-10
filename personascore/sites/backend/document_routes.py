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
from personascore.general.backend.store.documents import Document
from personascore.general.backend.store.files import GcsFileStore, LocalFileStore
from personascore.general.backend.store.projects import Project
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
    document_original_path,
    evidence_id_for_document,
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

    @router.post("/{document_id}/transfer", dependencies=write, operation_id="resume_document_upload")
    async def resume(
        *,
        document_id: str,
        body: UploadSpec,
        request: Request,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        staging: FileStore = Depends(quarantine),
    ) -> UploadSession:
        """Reissue a transfer only for the exact file committed by the original reservation."""
        return await _resume(document_id, body, request, project, store, staging=staging)

    @router.put("/{document_id}/content", dependencies=write, operation_id="transfer_document", status_code=204)
    async def transfer(
        document_id: str,
        request: Request,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        staging: FileStore = Depends(quarantine),
    ) -> Response:
        """Stream into a bounded local reservation when direct cloud transfer is unavailable."""
        await _transfer(document_id, request, project, store, staging)
        return Response(status_code=204)

    @router.post("/{document_id}/complete", dependencies=write, operation_id="complete_document_upload")
    async def complete(
        document_id: str,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        staging: FileStore = Depends(quarantine),
    ) -> DocumentStatus:
        """Finish transfer and queue preparation. Repeated calls return the same version."""
        await queue_preparation(document_id, project.scope, store, staging)
        return await status(document_id, project, store)

    @router.get("/{document_id}", dependencies=read, operation_id="get_document")
    async def status(document_id: str, project: Project = project_dep, store: Store = Depends(get_store)) -> DocumentStatus:
        """Read the original name and preparation status of one version."""
        row = await lookup(project.scope, document_id, store)
        return DocumentStatus(
            document_id=row.id,
            state=row.state,
            filename=row.filename,
            detail=row.detail,
            page_count=row.page_count,
            evidence_id=evidence_id_for_document(row.id) if row.state == "ready" else None,
        )

    @router.get(
        "/{document_id}/original", dependencies=read, operation_id="download_document_original", response_class=Response
    )
    async def original(
        document_id: str,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        files: FileStore = Depends(get_files),
    ) -> Response:
        """Download a scanned native original as an attachment."""
        row = await lookup(project.scope, document_id, store)
        capture = (
            await store.scoring_evidence.get(project.scope, evidence_id_for_document(row.id))
            if row.state == "ready"
            else None
        )
        if not capture or capture.document_id != row.id:
            raise HTTPException(404, "The original is unavailable.")
        return Response(
            await files.get_bytes(document_original_path(project.scope, row.id)),
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row.filename, safe=""),
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/{document_id}/cover", dependencies=read, operation_id="document_cover", response_class=Response)
    async def cover(
        document_id: str,
        project: Project = project_dep,
        store: Store = Depends(get_store),
        files: FileStore = Depends(get_files),
    ) -> Response:
        """Fetch the prepared first-page preview without transferring the full PDF."""
        row = await lookup(project.scope, document_id, store)
        capture = (
            await store.scoring_evidence.get(project.scope, evidence_id_for_document(row.id))
            if row.state == "ready"
            else None
        )
        if not capture or capture.document_id != row.id or not capture.cover_path:
            raise HTTPException(404, "The cover is unavailable.")
        return Response(
            await files.get_bytes(capture.cover_path),
            media_type="image/webp",
            headers={"Cache-Control": "private, max-age=3600"},
        )

    return router


async def _transfer(document_id: str, request: Request, project: Project, store: Store, staging: FileStore) -> None:
    """Stream the local transfer atomically and enforce the size bound during receipt."""
    row = await lookup(project.scope, document_id, store)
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
    document_id: str, scope: ProjectScope, store: Store, staging: FileStore, *, expected_generation: str | None = None
) -> None:
    """Validate a finalized object before queuing work from the browser, CLI, or Eventarc."""
    row = await lookup(scope, document_id, store)
    if row.state == "waiting":
        path = object_path(scope, row.id)
        if not await staging.exists(path) or await staging.size(path) != row.size:
            raise HTTPException(409, "The document has not finished uploading.")
        # Disregard stale notifications for a different object generation.
        generation = await staging.generation(path) if isinstance(staging, GcsFileStore) else None
        if expected_generation and generation != expected_generation:
            return
        await store.documents.preparing(scope, row.id, generation)
    if row.state in ("waiting", "preparing"):
        await enqueue(TASK, {**scope.filter(), "document_id": row.id}, dedupe=row.id)


async def _handoff(request_id: UUID, project: Project, store: Store) -> DocumentHandoff:
    scope = project.scope
    document_id = "doc_" + uuid5(NAMESPACE_URL, f"handoff/{scope.workspace_id}/{scope.project_id}/{request_id}").hex[:16]
    async with store.leases.hold(f"document-quota:{scope.workspace_id}") as held:
        if held is None or (
            not await store.documents.get(scope, document_id) and await store.documents.recent(scope) >= 100
        ):
            raise HTTPException(429, "Document intake is at capacity.")
        await store.documents.insert_once(
            scope,
            Document(
                id=document_id, workspace_id=scope.workspace_id, project_id=scope.project_id, filename="", size=0, sha256=""
            ),
        )
    return DocumentHandoff(
        document_id=document_id,
        browser_url=f"{get_settings().resolved_public_origin}/p/{project.id}/scorecards?upload={document_id}",
    )


async def _resume(
    document_id: str, body: UploadSpec, request: Request, project: Project, store: Store, *, staging: FileStore
) -> UploadSession:
    row = await lookup(project.scope, document_id, store)
    if row.state == "waiting" and not row.sha256:
        await store.documents.bind_file(project.scope, row.id, body.filename, body.size, body.sha256)
        row = await lookup(project.scope, document_id, store)
    if row.state != "waiting" or (row.sha256, row.size, row.filename) != (body.sha256, body.size, body.filename):
        raise HTTPException(409, "Choose the original file for this transfer.")
    url = await staging.begin_upload(
        object_path(project.scope, row.id), "application/octet-stream", row.size, request.headers.get("origin")
    )
    return UploadSession(document_id=row.id, upload_url=url)


def _available(settings: Settings = Depends(get_settings)) -> None:
    """Refuse new cloud reservations until both the scanner and staging bucket are configured."""
    if settings.runtime_environment == "cloud" and (not settings.document_origin or not settings.quarantine_bucket):
        raise HTTPException(503, "Document intake is unavailable.")
