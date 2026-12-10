# pyright: strict
"""File storage: page captures, source snapshots and anything else too large for the database.

Local directory in development and tests, Cloud Storage in the cloud. Paths are
always relative, under `project_folder(workspace_id, project_id)`.

The methods are async: aiofiles for the local directory, gcloud-aio-storage for Cloud Storage.

Large files (a data room export can be several gigabytes) never pass through memory whole: they are written with
`put_stream`, read back with `read_range`, and sent by the browser straight to storage through `begin_upload`,
because Cloud Run refuses request bodies over 32 MiB and Firebase Hosting cuts requests off after 60 seconds.
"""

from __future__ import annotations

import asyncio
import shutil
import tempfile
import urllib.parse
import uuid
from collections.abc import AsyncIterable, AsyncIterator, Awaitable, Callable
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import aiofiles
import aiofiles.os
import aiohttp
import httpx
from gcloud.aio.storage import Storage

from personascore.general.backend.config import REPO_ROOT, get_settings


class FileStore(Protocol):
    """What callers need from file storage.

    A Protocol, so the local and Cloud Storage backends and test fakes only have to match the methods. Paths are
    always relative, with forward slashes.
    """

    async def put_bytes(self, path: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        """Store `data` at `path`, replacing whatever was there."""
        ...

    async def get_bytes(self, path: str) -> bytes:
        """The bytes stored at `path`. Raises if there are none."""
        ...

    async def exists(self, path: str) -> bool:
        """Whether something is stored at `path`."""
        ...

    async def local_path(self, path: str) -> Path:
        """A path on the local filesystem holding the object (downloaded and cached if remote)."""
        ...

    async def size(self, path: str) -> int:
        """The size in bytes of what is stored at `path`. Raises if there is nothing."""
        ...

    async def read_range(self, path: str, start: int, length: int) -> bytes:
        """Up to `length` bytes from offset `start` (fewer at the end of the object)."""
        ...

    async def put_stream(
        self, path: str, chunks: AsyncIterable[bytes], content_type: str = "application/octet-stream"
    ) -> int:
        """Store what `chunks` yields at `path` without holding it all in memory; returns the bytes written.

        Nothing is visible at `path` until the last chunk is written, so a reader never sees half a file.
        """
        ...

    async def begin_upload(self, path: str, content_type: str, size: int, origin: str | None) -> str | None:
        """A URL the browser can PUT a file of `size` bytes to, storing it at `path`; None if the app must receive it.

        `origin` is the page's origin, which Cloud Storage needs to answer the browser's cross-origin PUT. The URL
        is itself the permission to write that one object, so it is handed only to the user who asked for it.
        """
        ...

    async def delete_tree(self, prefix: str) -> None:
        """Delete every object whose path starts with `prefix` (end it with "/" to mean a folder), for good.

        Repeating it is harmless: nothing left to delete is not an error, so a delete that failed part-way can be
        run again.
        """
        ...


# Size of each piece of a streamed read or write. Cloud Storage requires resumable-upload chunks in multiples of
# 256 KiB; 8 MiB keeps memory per transfer small while needing few round trips for a multi-gigabyte file.
CHUNK = 8 * 1024 * 1024


async def read_chunks(files: FileStore, path: str, chunk: int = CHUNK) -> AsyncIterator[bytes]:
    """The object at `path` in pieces of `chunk` bytes, for hashing or copying a file too big to hold in memory."""
    total = await files.size(path)
    for start in range(0, total, chunk):
        yield await files.read_range(path, start, min(chunk, total - start))


async def _rechunk(chunks: AsyncIterable[bytes], size: int) -> AsyncIterator[tuple[bytes, bool]]:
    """Regroup `chunks` into pieces of exactly `size` bytes (the last may be shorter), each flagged if it is last.

    Cloud Storage needs every chunk but the last to be a multiple of 256 KiB, and the last one to carry the total,
    so a piece is only sent once the next one is known to exist.
    """
    buf = bytearray()
    # One full piece held back, because whether it is the last can only be known once more data arrives.
    pending: bytes | None = None
    async for c in chunks:
        buf += c
        while len(buf) >= size:
            if pending is not None:
                yield pending, False
            pending = bytes(buf[:size])
            del buf[:size]
    # The stream has ended: the held piece is last unless a shorter remainder follows it.
    if buf:
        if pending is not None:
            yield pending, False
        yield bytes(buf), True
    elif pending is not None:
        yield pending, True
    else:
        yield b"", True  # an empty stream still creates an empty object


class LocalFileStore:
    """Files in a folder on this machine. The folder is ARTIFACT_STORE_ROOT."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        # Created up front (a blocking call, but only once per store) so the first write needs no special case.
        self.root.mkdir(parents=True, exist_ok=True)

    async def put_bytes(
        self,
        path: str,
        data: bytes,
        content_type: str = "application/octet-stream",  # noqa: ARG002  # part of FileStore; a local file keeps none
    ) -> None:
        """Write the file, creating its folders."""
        await _write(self.root / path, data)

    async def get_bytes(self, path: str) -> bytes:
        """Read the whole file."""
        async with aiofiles.open(self.root / path, "rb") as f:
            return await f.read()

    async def exists(self, path: str) -> bool:
        """Whether the file exists."""
        return await aiofiles.os.path.exists(self.root / path)

    async def local_path(self, path: str) -> Path:
        """The file itself: it is already on disk, so nothing is copied."""
        return self.root / path

    async def size(self, path: str) -> int:
        """The file's size, from its metadata."""
        return (await aiofiles.os.stat(self.root / path)).st_size

    async def read_range(self, path: str, start: int, length: int) -> bytes:
        """Seek and read; a read past the end returns what there is."""
        async with aiofiles.open(self.root / path, "rb") as f:
            await f.seek(start)
            return await f.read(length)

    async def put_stream(
        self,
        path: str,
        chunks: AsyncIterable[bytes],
        content_type: str = "application/octet-stream",  # noqa: ARG002  # part of FileStore; a local file keeps none
    ) -> int:
        """Write to a temporary name beside the target, then rename it into place, so the file appears whole."""
        target = self.root / path
        await aiofiles.os.makedirs(target.parent, exist_ok=True)
        # A unique temporary name: two writers of one path (a retried task) must not interleave in one file.
        part = target.with_name(f".{target.name}.{uuid.uuid4().hex}.part")
        written = 0
        try:
            async with aiofiles.open(part, "wb") as f:
                async for c in chunks:
                    await f.write(c)
                    written += len(c)
            # replace() is atomic on one filesystem, so a reader sees the old file or the whole new one.
            await aiofiles.os.replace(part, target)
        finally:
            # Left behind only when writing failed part-way; the target was never touched then.
            if await aiofiles.os.path.exists(part):
                await aiofiles.os.remove(part)
        return written

    async def begin_upload(self, path: str, content_type: str, size: int, origin: str | None) -> str | None:  # noqa: ARG002
        """None: in development the app receives the bytes itself (see the upload content route) and calls put_stream."""
        return None

    async def delete_tree(self, prefix: str) -> None:
        """Remove the folder `prefix` names and everything in it; a missing folder is already deleted."""
        await _remove_folder(self.root / prefix)


# Cloud Storage's JSON API endpoint for starting a resumable upload. gcloud-aio-storage starts these internally but
# does not hand out the session, which a browser upload needs, so they are started here with plain HTTP.
UPLOAD_API = "https://storage.googleapis.com/upload/storage/v1/b/{bucket}/o"

# A function returning a current OAuth access token for Cloud Storage; tests pass one that returns a fixed string.
TokenSource = Callable[[], Awaitable[str]]


class GcsFileStore:
    """Cloud Storage through gcloud-aio-storage, with downloads cached on local disk for DuckDB.

    Resumable uploads (browser sessions and `put_stream`) use httpx directly; `http` and `token` exist so tests
    can run them against a fake Cloud Storage instead of the real one.
    """

    def __init__(self, bucket: str, *, http: httpx.AsyncClient | None = None, token: TokenSource | None = None) -> None:
        self.bucket = bucket
        self._http = http
        self._token = token
        # DuckDB reads Parquet from a file path (analysis/backend/sql.py), so datasets are downloaded here once per
        # container. On Cloud Run the temp dir is in-memory and per instance, so the cache lasts as long as it does.
        self.cache = Path(tempfile.gettempdir()) / "personascore-files"
        self.cache.mkdir(parents=True, exist_ok=True)
        self._storage: Storage | None = None

    @property
    def storage(self) -> Storage:
        """The Cloud Storage client."""
        # Created on first use, inside the running event loop its HTTP session belongs to.
        if self._storage is None:
            self._storage = Storage()
        return self._storage

    async def put_bytes(self, path: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        """Upload the object with its content type."""
        await self.storage.upload(self.bucket, path, data, content_type=content_type)

    async def get_bytes(self, path: str) -> bytes:
        """Download the whole object."""
        return await self.storage.download(self.bucket, path)

    async def exists(self, path: str) -> bool:
        """Whether the object exists in the bucket."""
        # A metadata request is the cheapest existence check: it fetches no content. gcloud-aio raises aiohttp's
        # error for any non-2xx answer, so 404 means "absent" and anything else is a real failure.
        try:
            await self.storage.download_metadata(self.bucket, path)
        except aiohttp.ClientResponseError as e:
            if e.status == 404:
                return False
            raise
        return True

    async def local_path(self, path: str) -> Path:
        """A local copy of the object, downloaded once per container."""
        # Cached without invalidation: paths are keyed by record ids, and a new file version gets new ids, so the
        # app does not rewrite an object it may have cached.
        p = self.cache / path
        if not await aiofiles.os.path.exists(p):
            await _write(p, await self.get_bytes(path))
        return p

    async def size(self, path: str) -> int:
        """The object's size, from its metadata (Cloud Storage reports it as a decimal string)."""
        meta = await self.storage.download_metadata(self.bucket, path)
        return int(meta["size"])

    async def generation(self, path: str) -> str:
        """Identify the exact quarantined object selected for preparation."""
        return str((await self.storage.download_metadata(self.bucket, path))["generation"])

    async def version_bytes(self, path: str, generation: str, size: int) -> bytes:
        """Read only the reserved generation and its declared byte range."""
        url = "https://storage.googleapis.com/storage/v1/b/" + urllib.parse.quote(self.bucket, safe="")
        url += "/o/" + urllib.parse.quote(path, safe="")
        response = await self._client().get(
            url,
            params={"alt": "media", "generation": generation},
            headers={"Authorization": f"Bearer {await self._access_token()}", "Range": f"bytes=0-{size - 1}"},
            timeout=120,
        )
        response.raise_for_status()
        return response.content

    async def read_range(self, path: str, start: int, length: int) -> bytes:
        """An HTTP range request; Cloud Storage answers a range past the end with what there is."""
        if length <= 0:
            return b""
        # A generous timeout: the 10-second default is for small objects, and a range can be a whole chunk.
        return await self.storage.download(
            self.bucket, path, headers={"Range": f"bytes={start}-{start + length - 1}"}, timeout=120
        )

    async def put_stream(
        self, path: str, chunks: AsyncIterable[bytes], content_type: str = "application/octet-stream"
    ) -> int:
        """A resumable upload sent CHUNK bytes at a time; the object exists only once the last chunk lands."""
        session = await self._start_session(path, content_type, size=None, origin=None)
        http = self._client()
        offset = 0
        async for piece, last in _rechunk(chunks, CHUNK):
            end = offset + len(piece)
            # `bytes a-b/*` while the total is unknown; the last chunk states it, which finishes the upload. An empty
            # file is a single request with `bytes */0`.
            total = str(end) if last else "*"
            span = f"bytes {offset}-{end - 1}/{total}" if piece else f"bytes */{total}"
            r = await http.put(session, content=piece, headers={"Content-Range": span}, timeout=300)
            # 308 "Resume Incomplete" acknowledges a middle chunk; 200 or 201 completes the object.
            if r.status_code not in (200, 201, 308):
                r.raise_for_status()
                raise httpx.HTTPStatusError(f"unexpected {r.status_code}", request=r.request, response=r)
            offset = end
        return offset

    async def list_jsonl(self, prefix: str) -> list[str]:
        """List every result shard below a provider-owned output directory."""
        names: list[str] = []
        params = {"prefix": prefix}
        while True:
            page = await self.storage.list_objects(self.bucket, params=params)
            names.extend(item["name"] for item in page.get("items", []) if item["name"].endswith(".jsonl"))
            token = page.get("nextPageToken")
            if not token:
                return names
            params["pageToken"] = token

    async def delete_tree(self, prefix: str) -> None:
        """Delete every object under `prefix`, one listing page at a time, and drop their cached downloads.

        Cloud Storage has no folders and no bulk delete, so each object is listed and deleted on its own. A 404 means
        someone else deleted it first, which is the outcome wanted.
        """
        params = {"prefix": prefix}
        while True:
            # A page of names (a thousand by default); an empty prefix match has no "items" at all.
            page = await self.storage.list_objects(self.bucket, params=params)
            for item in page.get("items", []):
                try:
                    await self.storage.delete(self.bucket, item["name"])
                except aiohttp.ClientResponseError as e:
                    if e.status != 404:
                        raise
            token = page.get("nextPageToken")
            if not token:
                break
            # Deleting does not shift later pages: the token marks a position by name, not by count.
            params = {"prefix": prefix, "pageToken": token}
        # The download cache mirrors bucket paths, so the same prefix is the cached copies' folder.
        await _remove_folder(self.cache / prefix)

    async def begin_upload(self, path: str, content_type: str, size: int, origin: str | None) -> str | None:
        """A resumable session URI the browser PUTs the file to; it carries its own permission, so no token is sent."""
        return await self._start_session(path, content_type, size=size, origin=origin)

    async def _start_session(self, path: str, content_type: str, *, size: int | None, origin: str | None) -> str:
        """Start a resumable upload of `path` and return its session URI (the `Location` of the answer)."""
        headers = {
            "Authorization": f"Bearer {await self._access_token()}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": content_type,
        }
        if size is not None:
            # Declared up front so Cloud Storage refuses a browser upload that sends more than was announced.
            headers["X-Upload-Content-Length"] = str(size)
        if origin:
            # Cloud Storage answers later requests on the session with CORS headers only for the origin given here.
            headers["Origin"] = origin
        url = UPLOAD_API.format(bucket=urllib.parse.quote(self.bucket, safe=""))
        r = await self._client().post(
            url,
            params={"uploadType": "resumable", "name": path, **({"ifGenerationMatch": "0"} if size is not None else {})},
            json={"name": path, "contentType": content_type},
            headers=headers,
        )
        r.raise_for_status()
        return r.headers["Location"]

    def _client(self) -> httpx.AsyncClient:
        """The HTTP client for resumable uploads, created on first use inside the running event loop."""
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=60)
        return self._http

    async def _access_token(self) -> str:
        """A current access token: the injected source in tests, else the one gcloud-aio-storage already manages."""
        if self._token is not None:
            return await self._token()
        return await self.storage.token.get() or ""

    async def close(self) -> None:
        """Close the HTTP sessions, if any were opened."""
        if self._storage is not None:
            await self._storage.close()
            self._storage = None
        if self._http is not None:
            await self._http.aclose()
            self._http = None


async def _write(p: Path, data: bytes) -> None:
    """Write `data` to `p`, creating its folders first (paths nest by workspace and project)."""
    await aiofiles.os.makedirs(p.parent, exist_ok=True)
    async with aiofiles.open(p, "wb") as f:
        await f.write(data)


async def _remove_folder(folder: Path) -> None:
    """Delete `folder` and its contents in a worker thread (the walk blocks); a folder that is not there is fine."""
    # ignore_errors would also hide a permission failure, which must surface; only "not there" is ignored.
    if await aiofiles.os.path.exists(folder):
        await asyncio.to_thread(shutil.rmtree, folder)


@lru_cache
def get_files() -> FileStore:
    """The process-wide store for the validated local or GCS file backend."""
    # Cached so every caller shares one store, and so the GCS client's HTTP session and download cache are shared.
    s = get_settings()
    if s.artifact_store_backend == "gcs":
        return GcsFileStore(s.gcs_bucket)
    return LocalFileStore(str(REPO_ROOT / s.artifact_store_root))


def project_folder(workspace_id: str, project_id: str) -> str:
    """The prefix of every file a project stores, whatever its kind: what deleting the project removes.

    Nested under the workspace, so one tenant's files sit under one prefix. It ends with "/" so it is never the
    start of another project's paths (project `p1` is not a prefix of `p10`).
    """
    return f"workspaces/{workspace_id}/projects/{project_id}/"
