# pyright: strict
"""Reserve a bounded private upload and publish scanned document evidence once per immutable version."""

import asyncio
import hashlib
import re
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from personascore.general.backend.config import get_settings
from personascore.general.backend.store import FileStore, Store, get_files, project_folder
from personascore.general.backend.store.captures import Capture
from personascore.general.backend.store.files import GcsFileStore, LocalFileStore
from personascore.general.backend.store.uploads import Upload
from personascore.general.backend.work import task
from personascore.ontology.backend import now
from personascore.ontology.backend.enums import CaptureOutcome, Viewport
from personascore.ontology.backend.ids import new_id
from personascore.ontology.backend.scope import ProjectScope
from personascore.sites.backend.capture import capture_folder
from personascore.sites.backend.documents import FORMATS, MAX_BYTES, read_original
from personascore.sites.backend.remote import identity_token

TASK = "documents.prepare"


class UploadSpec(BaseModel):
    """A private native document the caller intends to score."""

    filename: str = Field(min_length=1, max_length=180, description="Filename including the native extension.")
    size: int = Field(gt=0, le=MAX_BYTES, description="Exact number of input bytes.")
    sha256: str = Field(pattern="^[0-9a-f]{64}$", description="SHA-256 of the original bytes.")

    @field_validator("filename")
    @classmethod
    def supported(cls, value: str) -> str:
        """Keep user names out of paths and headers."""
        if re.search(r"[/\\\x00-\x1f\x7f]", value) or Path(value).suffix.lower() not in FORMATS:
            raise ValueError("Choose a supported document with a plain filename.")
        return value


class UploadSession(BaseModel):
    """Where a file-capable client may transfer this one document."""

    id: str = Field(description="Immutable document version.")
    upload_url: str | None = Field(description="Private resumable transfer URI, or null for local authenticated transfer.")


class DocumentHandoff(BaseModel):
    """Reference to an authenticated file-selection page."""

    id: str = Field(description="Document version to check and score.")
    browser_url: str = Field(description="Signed-in upload page for the person who owns the file.")


class DocumentStatus(BaseModel):
    """Preparation progress safe to return to a member of the project."""

    id: str = Field(description="Project-scoped document version.")
    filename: str = Field(description="Original display filename.")
    state: str = Field(description="Preparation status.")
    detail: str | None = Field(description="Reason preparation failed.")
    pages: int = Field(description="Number of printable pages.")


class Rendered(BaseModel):
    """Inert artifacts returned by the isolated renderer."""

    model_config = ConfigDict(ser_json_bytes="base64", val_json_bytes="base64")
    pdf: bytes = Field(description="Inert PDF sent to the grader.")
    cover: bytes = Field(description="Cover thumbnail encoded as WebP.")
    pages: int = Field(ge=1, le=12, description="Prepared page count.")


@lru_cache
def quarantine() -> FileStore:
    """Use separate retention and permissions for untrusted inputs."""
    settings = get_settings()
    if settings.files_backend == "gcs":
        if not settings.quarantine_bucket or settings.quarantine_bucket == settings.gcs_bucket:
            raise HTTPException(503, "Document intake storage is unavailable.")
        return GcsFileStore(settings.quarantine_bucket)
    return LocalFileStore(Path(settings.files_root) / ".quarantine")


async def close_quarantine() -> None:
    """Release the worker's bucket client in the same loop that opened it."""
    if quarantine.cache_info().currsize:
        files = quarantine()
        if isinstance(files, GcsFileStore):
            await files.close()
        quarantine.cache_clear()


def object_path(scope: ProjectScope, uid: str) -> str:
    """Use only scoped server-generated identifiers in object names."""
    return f"{project_folder(scope.org_id, scope.project_id)}uploads/{uid}/original"


async def issue_upload(
    spec: UploadSpec,
    scope: ProjectScope,
    store: Store,
    files: FileStore,
    origin: str | None,
    *,
    request_id: UUID | None = None,
) -> UploadSession:
    """Reserve capacity before creating a transfer session."""
    row = await _reserve(spec, scope, store, request_id)
    if row.state != "waiting":
        return UploadSession(id=row.id, upload_url=None)
    url = await files.begin_upload(object_path(scope, row.id), "application/octet-stream", spec.size, origin)
    return UploadSession(id=row.id, upload_url=url)


async def _reserve(spec: UploadSpec, scope: ProjectScope, store: Store, request_id: UUID | None) -> Upload:
    async with store.leases.hold(f"document-quota:{scope.org_id}") as held:
        if held is None:
            raise HTTPException(429, "Busy reserving an upload. Try again.")
        uid = (
            "cap_" + uuid5(NAMESPACE_URL, f"{scope.org_id}/{scope.project_id}/{request_id}").hex[:16]
            if request_id
            else new_id("cap")
        )
        # A retried client reuses its version only when the exact byte commitment matches.
        prior = await store.uploads.get(scope, uid)
        if prior:
            if (prior.filename, prior.size, prior.sha256) != (spec.filename, spec.size, spec.sha256):
                raise HTTPException(409, "This request ID was already used for another file.")
            return prior
        # Count only new reservations against the daily limit.
        if await store.uploads.recent(scope) >= 100:
            raise HTTPException(429, "The daily document intake limit was reached.")
        return await store.uploads.insert(
            scope, Upload(id=uid, org_id=scope.org_id, project_id=scope.project_id, **spec.model_dump())
        )


async def lookup(scope: ProjectScope, uid: str, store: Store) -> Upload:
    """Read only the project's own reservation."""
    row = await store.uploads.get(scope, uid)
    if row is None:
        raise HTTPException(404, "Document not found.")
    if row.state == "waiting" and row.created_at + timedelta(days=1) <= now():
        raise HTTPException(410, "Upload expired. Choose the file again.")
    return row


async def render(data: bytes, suffix: str) -> Rendered:
    """Only an IAM-authenticated isolated scanner may release document evidence."""
    settings = get_settings()
    origin = settings.document_origin
    headers = {"Content-Type": "application/octet-stream"}
    if origin:
        headers["Authorization"] = f"Bearer {await identity_token(origin)}"
    elif settings.env == "local" and settings.local_document_port:
        origin = f"http://127.0.0.1:{settings.local_document_port}"
    else:
        raise ValueError("The document preparation service is unavailable.")
    # Rendering has a separate deadline from the upload and scoring requests.
    async with httpx.AsyncClient(timeout=180) as client:
        response = await client.post(
            f"{origin}/prepare",
            params={"suffix": suffix},
            content=data,
            headers=headers,
        )
    if response.status_code == 422:
        raise ValueError("The file could not be safely prepared. Check its format, encryption, and page count.")
    response.raise_for_status()
    return Rendered.model_validate_json(response.content)


@task(TASK)
async def prepare_upload(org_id: str, project_id: str, upload_id: str) -> None:
    """Handle redeliveries and publish only a complete, verified capture."""
    await _prepare_reserved(Store(), ProjectScope(org_id=org_id, project_id=project_id), upload_id)


async def _prepare_reserved(store: Store, scope: ProjectScope, upload_id: str) -> None:
    async with store.leases.hold(f"document:{upload_id}") as held:
        if held is None:
            return
        row = await lookup(scope, upload_id, store)
        if row.state != "preparing":
            return
        # A retry after evidence publication only needs to finish the status update.
        existing = await store.captures.get(scope, row.id)
        if existing:
            await store.uploads.transition(scope, row.id, "preparing", "ready", pages=existing.frames)
            return
        staging, files = quarantine(), get_files()
        # Only release evidence from the original byte sequence reserved by the caller.
        path = object_path(scope, row.id)
        try:
            if await staging.size(path) != row.size:
                raise ValueError("File size changed. Upload the document again.")
            data = (
                await staging.version_bytes(path, row.generation, row.size)
                if isinstance(staging, GcsFileStore) and row.generation
                else await staging.read_range(path, 0, row.size)
            )
            if hashlib.sha256(data).hexdigest() != row.sha256:
                raise ValueError("File contents changed. Upload the document again.")
            output = await render(data, Path(row.filename).suffix.lower())
            # Store every output before making this version available to score.
            folder = capture_folder(scope, row.id)
            await files.put_bytes(folder + "original", data)
            await files.put_bytes(folder + "evidence.pdf", output.pdf, "application/pdf")
            await files.put_bytes(folder + "cover.webp", output.cover, "image/webp")
            await store.captures.insert_once(
                scope,
                Capture(
                    id=row.id,
                    org_id=scope.org_id,
                    project_id=scope.project_id,
                    url=row.filename,
                    viewport=Viewport.desktop,
                    outcome=CaptureOutcome.ok,
                    frames=output.pages,
                    preparation_version="native-v1",
                    original_digest=row.sha256,
                    original_path=folder + "original",
                    pdf_path=folder + "evidence.pdf",
                    cover_path=folder + "cover.webp",
                    digest=hashlib.sha256(output.pdf).hexdigest(),
                ),
            )
            await store.uploads.transition(scope, row.id, "preparing", "ready", pages=output.pages)
        except ValueError as error:
            await store.uploads.transition(scope, row.id, "preparing", "failed", detail=str(error))
        await staging.delete_tree(path.rsplit("/", 1)[0] + "/")


async def prepare_installed(path: Path, scope: ProjectScope, store: Store) -> Capture:
    """Submit an installation CLI file to the same scan and publication path as a hosted upload."""
    data = await asyncio.to_thread(read_original, path)
    spec = UploadSpec(filename=path.name, size=len(data), sha256=hashlib.sha256(data).hexdigest())
    row = await _reserve(spec, scope, store, None)
    staging = quarantine()
    key = object_path(scope, row.id)
    await staging.put_bytes(key, data)
    generation = await staging.generation(key) if isinstance(staging, GcsFileStore) else None
    await store.uploads.preparing(scope, row.id, generation)
    return await _wait_for_preparation(store, scope, row.id)


async def _wait_for_preparation(store: Store, scope: ProjectScope, uid: str) -> Capture:
    """Join a concurrent Eventarc delivery and take over if its lease is subsequently released."""
    deadline = asyncio.get_running_loop().time() + 240
    while True:
        await _prepare_reserved(store, scope, uid)
        status = await lookup(scope, uid, store)
        if status.state != "preparing":
            break
        if asyncio.get_running_loop().time() >= deadline:
            raise ValueError(f"Document {uid} is still preparing.")
        await asyncio.sleep(1)
    # A failed scan never releases evidence, even when another process handled the conversion.
    capture = await store.captures.get(scope, uid)
    if status.state != "ready" or capture is None:
        raise ValueError(status.detail or "Document preparation failed.")
    return capture
