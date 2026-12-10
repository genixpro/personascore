"""The file stores' streaming primitives: ranged reads, streamed writes and browser upload sessions.

Large data room files must never be held in memory whole, so these are what ZIP intake and connector sync build on.
The Cloud Storage store is exercised against a fake of Cloud Storage's resumable-upload protocol (httpx
MockTransport); tests never call the real service.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

import aiohttp
import httpx
import pytest

from personascore.general.backend.config import Settings
from personascore.general.backend.store import files as files_module  # `files` is the conftest's fixture
from personascore.general.backend.store.files import CHUNK, GcsFileStore, LocalFileStore, read_chunks

pytestmark = [pytest.mark.unit]


async def _stream(*pieces: bytes) -> AsyncIterator[bytes]:
    """Yield the given pieces, as an upload body or an archive member arrives."""
    for p in pieces:
        yield p


@pytest.fixture
def local(tmp_path) -> LocalFileStore:
    return LocalFileStore(tmp_path / "files")


async def test_local_put_stream_writes_the_whole_file_and_reports_its_size(local):
    """Streamed pieces land as one file with exactly their bytes, and the count of bytes written is returned."""
    written = await local.put_stream("projects/p/a.bin", _stream(b"abc", b"", b"defg"))
    assert written == 7, f"expected 7 bytes written, got {written}"
    assert await local.get_bytes("projects/p/a.bin") == b"abcdefg", "stored bytes differ from the stream"
    assert await local.size("projects/p/a.bin") == 7, "size() should report the stored length"


async def test_local_put_stream_leaves_nothing_behind_when_the_stream_fails(local):
    """A stream that fails part-way leaves neither the target nor a temporary file."""

    async def broken() -> AsyncIterator[bytes]:
        yield b"partial"
        raise ConnectionError("upload dropped")

    with pytest.raises(ConnectionError):
        await local.put_stream("projects/p/b.bin", broken())
    folder = local.root / "projects/p"
    assert not await local.exists("projects/p/b.bin"), "a failed write must not create the target"
    assert list(folder.iterdir()) == [], f"temporary files were left: {list(folder.iterdir())}"


async def test_local_read_range_returns_the_slice_and_stops_at_the_end(local):
    """A range read returns the requested bytes, and fewer when it runs past the end."""
    await local.put_bytes("x.bin", b"0123456789")
    assert await local.read_range("x.bin", 2, 3) == b"234", "middle slice"
    assert await local.read_range("x.bin", 8, 10) == b"89", "a range past the end returns what there is"


async def test_read_chunks_covers_the_file_in_order(local):
    """read_chunks yields the whole object in order, so a hash of the chunks equals a hash of the file."""
    data = bytes(range(256)) * 41  # 10,496 bytes: not a multiple of the chunk size used below
    await local.put_bytes("y.bin", data)
    digest = hashlib.sha256()
    async for c in read_chunks(local, "y.bin", chunk=1000):
        digest.update(c)
    assert digest.hexdigest() == hashlib.sha256(data).hexdigest(), "chunked hash differs from the whole-file hash"


async def test_local_begin_upload_returns_none_so_the_app_receives_the_bytes(local):
    """In development there is no storage service to upload to, so the browser sends the file to the app."""
    assert await local.begin_upload("p", "application/zip", 10, "http://localhost:5173") is None


@dataclass
class _Session:
    """One resumable upload in the fake: the object it writes, the bytes received so far, the start headers."""

    name: str
    headers: dict[str, str]
    data: bytes = b""


@dataclass
class FakeGcs:
    """Just enough of Cloud Storage's resumable upload protocol to check what the store sends.

    Starting a session answers with a Location; each PUT appends its Content-Range bytes, answering 308 until the
    range names the total, then 200. Every request is recorded for the assertions.
    """

    objects: dict[str, bytes] = field(default_factory=dict)
    sessions: dict[str, _Session] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "POST":
            name = request.url.params["name"]
            sid = f"s{len(self.sessions)}"
            self.sessions[sid] = _Session(name=name, headers=dict(request.headers))
            return httpx.Response(200, headers={"Location": f"https://storage.example/session/{sid}"})
        sid = request.url.path.rsplit("/", 1)[-1]
        session = self.sessions[sid]
        span = request.headers["Content-Range"]
        m = re.fullmatch(r"bytes (?:(\d+)-(\d+)|\*)/(\d+|\*)", span)
        assert m, f"malformed Content-Range {span!r}"
        if m.group(1) is not None:
            assert int(m.group(1)) == len(session.data), f"chunk at {m.group(1)} does not follow on"
        session.data += request.content
        if m.group(3) != "*":
            self.objects[session.name] = session.data
            return httpx.Response(200)
        return httpx.Response(308)


@pytest.fixture
def gcs() -> tuple[GcsFileStore, FakeGcs]:
    fake = FakeGcs()

    async def token() -> str:
        return "test-token"

    store = GcsFileStore("bucket", http=httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)), token=token)
    return store, fake


async def test_gcs_put_stream_sends_full_chunks_then_a_final_one_with_the_total(gcs):
    """Every chunk but the last is CHUNK bytes with an open total; the last names the total, completing the object."""
    store, fake = gcs
    data = b"a" * CHUNK + b"b" * CHUNK + b"c" * 10
    # Fed in uneven pieces, as a network stream arrives, to check the store regroups them.
    written = await store.put_stream("projects/p/big.zip", _stream(data[:5], data[5 : CHUNK + 3], data[CHUNK + 3 :]))
    assert written == len(data), f"expected {len(data)} bytes written, got {written}"
    assert fake.objects["projects/p/big.zip"] == data, "the object's bytes differ from the stream"
    spans = [r.headers["Content-Range"] for r in fake.requests if r.method == "PUT"]
    total = len(data)
    expected = [f"bytes 0-{CHUNK - 1}/*", f"bytes {CHUNK}-{2 * CHUNK - 1}/*", f"bytes {2 * CHUNK}-{total - 1}/{total}"]
    assert spans == expected, f"unexpected chunking {spans}"


async def test_gcs_put_stream_of_an_exact_multiple_marks_the_last_full_chunk_final(gcs):
    """When the data ends on a chunk boundary, the last full chunk carries the total (no empty trailing request)."""
    store, fake = gcs
    await store.put_stream("e.bin", _stream(b"x" * CHUNK))
    spans = [r.headers["Content-Range"] for r in fake.requests if r.method == "PUT"]
    assert spans == [f"bytes 0-{CHUNK - 1}/{CHUNK}"], f"unexpected chunking {spans}"


async def test_gcs_put_stream_of_nothing_creates_an_empty_object(gcs):
    """An empty stream still finishes the upload, with the `*/0` range Cloud Storage expects."""
    store, fake = gcs
    assert await store.put_stream("empty.txt", _stream()) == 0
    assert fake.objects["empty.txt"] == b"", "an empty object should exist"


async def test_gcs_begin_upload_declares_size_type_and_origin_for_the_browser(gcs):
    """The session announces the size and type and names the page's origin, so the browser's PUT passes CORS."""
    store, fake = gcs
    url = await store.begin_upload(
        "projects/p/uploads/u/room.zip", "application/zip", 1234, "https://app.personascore.example"
    )
    assert url == "https://storage.example/session/s0", f"expected the session URI, got {url}"
    headers = fake.sessions["s0"].headers
    assert headers["x-upload-content-length"] == "1234", "the announced size must be sent"
    assert headers["x-upload-content-type"] == "application/zip", "the content type must be sent"
    assert headers["origin"] == "https://app.personascore.example", "the page origin must be sent for CORS"
    assert headers["authorization"] == "Bearer test-token", "starting a session needs the app's credentials"


async def test_gcs_put_stream_raises_when_storage_refuses_a_chunk():
    """A refused chunk fails the write instead of reporting a file that was never stored."""

    def refuse(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, headers={"Location": "https://storage.example/session/x"})
        return httpx.Response(503)

    async def token() -> str:
        return "t"

    store = GcsFileStore("bucket", http=httpx.AsyncClient(transport=httpx.MockTransport(refuse)), token=token)
    with pytest.raises(httpx.HTTPStatusError):
        await store.put_stream("f.bin", _stream(b"data"))


async def test_local_put_bytes_creates_folders_and_replaces_earlier_contents(local):
    """put_bytes writes into nested folders it creates, and a second write to the path replaces the first."""
    path = files_module.project_folder("workspace_o", "proj_p") + "captures/evd_1/3.png"
    assert not await local.exists(path), "nothing is stored before the first write"
    await local.put_bytes(path, b"first")
    await local.put_bytes(path, b"second")
    assert await local.get_bytes(path) == b"second", "a second write must replace the first"
    assert await local.local_path(path) == local.root / path, "a local file is its own local path, not a copy"


async def test_local_put_stream_replaces_an_existing_file_whole(local):
    """Streaming onto an existing path swaps the whole file in, leaving no temporary file beside it."""
    await local.put_bytes("projects/p/c.bin", b"old contents, longer than the new")
    await local.put_stream("projects/p/c.bin", _stream(b"new"))
    assert await local.get_bytes("projects/p/c.bin") == b"new", "the stream must replace the file, not patch it"
    assert [p.name for p in (local.root / "projects/p").iterdir()] == ["c.bin"], "no temporary file may remain"


async def test_read_chunks_of_an_empty_file_yields_nothing(local):
    """An empty object has no chunks, so hashing or copying it reads nothing."""
    await local.put_bytes("empty.bin", b"")
    chunks = [c async for c in files_module.read_chunks(local, "empty.bin", chunk=4)]
    assert chunks == [], f"expected no chunks for an empty file, got {chunks}"


async def test_local_delete_tree_removes_everything_under_the_prefix_and_nothing_else(local):
    """Deleting a project's folder removes all its files at any depth, leaves other projects' files, and may be repeated."""
    await local.put_bytes("projects/p1/files/doc/CIM.pdf", b"cim")
    await local.put_bytes("projects/p1/pages/doc/1.json", b"{}")
    await local.put_bytes("projects/p10/files/doc/Other.pdf", b"other")  # shares the prefix text, not the folder
    await local.delete_tree("projects/p1/")
    assert not (local.root / "projects/p1").exists(), "the project's folder must be gone"
    assert await local.exists("projects/p10/files/doc/Other.pdf"), "another project's files must stay"
    await local.delete_tree("projects/p1/")  # nothing left: must not raise


def test_project_folder_ends_with_a_slash_so_it_never_covers_another_project():
    """`project_folder` is the prefix of every stored path of the project, and of no other project's (p1 vs p10)."""
    folder = files_module.project_folder("workspace_o", "p1")
    assert folder == "workspaces/workspace_o/projects/p1/", f"unexpected folder {folder}"
    other = files_module.project_folder("workspace_o", "p10")
    assert not other.startswith(folder), f"{folder} must not cover project p10's {other}"


def test_project_folders_of_different_organizations_never_overlap():
    """The workspace comes first in the path, so one tenant's files sit under one prefix and no other's."""
    mine = files_module.project_folder("workspace_a", "proj_1")
    theirs = files_module.project_folder("workspace_b", "proj_1")
    assert mine != theirs, "the same project id in two workspaces must not share a folder"
    assert mine.startswith("workspaces/workspace_a/"), f"{mine} must sit under its workspace"
    assert not theirs.startswith("workspaces/workspace_a/"), f"{theirs} must not sit under another workspace"


class _FakeStorage:
    """The slice of gcloud-aio-storage's Storage that GcsFileStore uses, over a dict of objects."""

    def __init__(self, objects: dict[str, bytes], *, metadata_status: int | None = None) -> None:
        self.objects = objects
        self.metadata_status = metadata_status
        self.downloads: list[tuple[str, dict[str, str] | None]] = []
        self.closed = False

    async def upload(self, bucket: str, path: str, data: bytes, content_type: str) -> None:
        self.objects[path] = data

    async def download(self, bucket: str, path: str, headers: dict[str, str] | None = None, **_kw: object) -> bytes:
        self.downloads.append((path, headers))
        data = self.objects[path]
        # Honour a Range header as Cloud Storage does, returning what there is past the end.
        if headers and "Range" in headers:
            start, end = (int(x) for x in headers["Range"].removeprefix("bytes=").split("-"))
            return data[start : end + 1]
        return data

    async def download_metadata(self, bucket: str, path: str) -> dict[str, str]:
        # gcloud-aio raises aiohttp's error for any non-2xx answer; mimic that for a missing object or a set status.
        status = self.metadata_status or (200 if path in self.objects else 404)
        if status != 200:
            raise aiohttp.ClientResponseError(request_info=None, history=(), status=status)  # type: ignore[arg-type]
        return {"size": str(len(self.objects[path]))}

    async def list_objects(self, bucket: str, *, params: dict[str, str] | None = None, **_kw: object) -> dict[str, object]:
        # Pages of two names, so a delete that reads only the first page leaves objects behind and fails its test.
        params = params or {}
        # The token is the last name returned, as Cloud Storage's marks a position by name: deleting what one page
        # listed does not make the next page skip anything.
        after = params.get("pageToken", "")
        names = sorted(n for n in self.objects if n.startswith(params.get("prefix", "")) and n > after)
        page: dict[str, object] = {"items": [{"name": n} for n in names[:2]]}
        if len(names) > 2:
            page["nextPageToken"] = names[1]
        return page

    async def delete(self, bucket: str, object_name: str, **_kw: object) -> str:
        # A missing object answers 404, as Cloud Storage does when someone else deleted it first.
        if object_name not in self.objects:
            raise aiohttp.ClientResponseError(request_info=None, history=(), status=404)  # type: ignore[arg-type]
        del self.objects[object_name]
        return ""

    async def close(self) -> None:
        self.closed = True


def _gcs_over(storage: _FakeStorage, cache: Path) -> GcsFileStore:
    """A GcsFileStore whose Storage client is `storage` and whose download cache is the test's own folder."""
    store = GcsFileStore("bucket")
    store._storage = storage  # type: ignore[assignment]  # the client is the boundary being faked
    store.cache = cache  # never the shared temp folder, so parallel tests don't see each other's downloads
    return store


async def test_gcs_exists_is_false_only_for_a_missing_object(tmp_path):
    """A 404 on the metadata means absent; any other refusal is a real failure and must not read as "absent"."""
    store = _gcs_over(_FakeStorage({"a.pdf": b"x"}), tmp_path)
    assert await store.exists("a.pdf") is True, "a stored object must exist"
    assert await store.exists("missing.pdf") is False, "a 404 must mean the object is absent"
    denied = _gcs_over(_FakeStorage({}, metadata_status=403), tmp_path)
    with pytest.raises(aiohttp.ClientResponseError) as caught:
        await denied.exists("a.pdf")
    assert caught.value.status == 403, f"a refusal must surface as itself, got status {caught.value.status}"


async def test_gcs_round_trips_bytes_and_reports_size_from_metadata(tmp_path):
    """put_bytes then get_bytes returns the same bytes, and size() reads Cloud Storage's decimal string as an int."""
    store = _gcs_over(_FakeStorage({}), tmp_path)
    await store.put_bytes("projects/p/x.json", b'{"a": 1}', content_type="application/json")
    assert await store.get_bytes("projects/p/x.json") == b'{"a": 1}', "the downloaded bytes must match the upload"
    assert await store.size("projects/p/x.json") == 8, "size() must parse the metadata's size"


async def test_gcs_read_range_asks_for_an_inclusive_byte_range_and_skips_empty_reads(tmp_path):
    """A range of `length` bytes from `start` is `bytes=start-(start+length-1)`; a zero-length read sends nothing."""
    storage = _FakeStorage({"y.bin": b"0123456789"})
    store = _gcs_over(storage, tmp_path)
    assert await store.read_range("y.bin", 2, 3) == b"234", "the range read must return the requested slice"
    assert storage.downloads == [("y.bin", {"Range": "bytes=2-4"})], f"unexpected range request {storage.downloads}"
    assert await store.read_range("y.bin", 5, 0) == b"", "a zero-length read returns nothing"
    assert len(storage.downloads) == 1, "a zero-length read must not call Cloud Storage (an inverted range is invalid)"


async def test_gcs_local_path_downloads_once_and_reuses_the_copy(tmp_path):
    """The first local_path downloads the object into the cache; later calls reuse the file without downloading."""
    storage = _FakeStorage({"projects/p/datasets/ds_1.parquet": b"PAR1"})
    store = _gcs_over(storage, tmp_path)
    first = await store.local_path("projects/p/datasets/ds_1.parquet")
    second = await store.local_path("projects/p/datasets/ds_1.parquet")
    assert first == second == tmp_path / "projects/p/datasets/ds_1.parquet", f"unexpected cache path {first}"
    assert first.read_bytes() == b"PAR1", "the cached copy must hold the object's bytes"
    assert len(storage.downloads) == 1, f"expected one download, got {len(storage.downloads)}"


async def test_gcs_close_releases_both_clients_and_can_be_called_again(tmp_path):
    """close() shuts the Storage client and the upload HTTP client, and a second close is harmless."""
    storage = _FakeStorage({})
    store = _gcs_over(storage, tmp_path)
    http = store._client()  # opened as put_stream would open it
    await store.close()
    assert storage.closed and http.is_closed, "both clients must be closed"
    await store.close()  # nothing left to close; must not raise


async def test_gcs_without_an_injected_token_uses_the_storage_clients_token(tmp_path):
    """In the cloud the upload session is authorised with the token gcloud-aio-storage already manages."""

    class _Token:
        async def get(self) -> str:
            return "managed-token"

    storage = _FakeStorage({})
    storage.token = _Token()  # type: ignore[attr-defined]  # the attribute GcsFileStore reads
    store = _gcs_over(storage, tmp_path)
    assert await store._access_token() == "managed-token", "the managed token must be used when none is injected"


@pytest.mark.parametrize(("backend", "kind"), [("gcs", GcsFileStore), ("local", LocalFileStore)])
def test_get_files_picks_the_backend_the_settings_name(monkeypatch, tmp_path, backend, kind):
    """Each validated file backend opens its own type of store."""
    monkeypatch.setattr(
        files_module,
        "get_settings",
        lambda: Settings(artifact_store_backend=backend, artifact_store_root=str(tmp_path / "f"), gcs_bucket="b"),
    )
    files_module.get_files.cache_clear()
    try:
        chosen = files_module.get_files()
        assert isinstance(chosen, kind), f"artifact_store_backend={backend!r} must give {kind.__name__}, got {type(chosen)}"
        assert files_module.get_files() is chosen, "the store must be shared by every caller in the process"
    finally:
        # Forget the store made from the faked settings, so later tests get the real one.
        files_module.get_files.cache_clear()


async def test_gcs_delete_tree_deletes_every_page_of_objects_under_the_prefix(tmp_path):
    """Every object under the prefix is deleted, across listing pages, with its cached copy; others stay."""
    storage = _FakeStorage({f"projects/p1/files/{n}.pdf": b"x" for n in range(5)} | {"projects/p10/a.pdf": b"y"})
    store = _gcs_over(storage, tmp_path)
    await store.local_path("projects/p1/files/0.pdf")  # a cached download, which must go too
    await store.delete_tree("projects/p1/")
    assert list(storage.objects) == ["projects/p10/a.pdf"], (
        f"expected only the other project's object, got {list(storage.objects)}"
    )
    assert not (tmp_path / "projects/p1").exists(), "the cached copies of the project's files must be removed"


async def test_gcs_delete_tree_ignores_an_object_already_gone(tmp_path):
    """An object deleted by someone else between listing and deleting (404) does not fail the delete."""
    storage = _FakeStorage({"projects/p1/a.pdf": b"x", "projects/p1/b.pdf": b"y"})
    original = storage.delete

    async def racing(bucket: str, object_name: str, **kw: object) -> str:
        storage.objects.pop("projects/p1/b.pdf", None)  # someone else got there first
        return await original(bucket, object_name, **kw)

    storage.delete = racing  # type: ignore[method-assign]  # the client is the boundary being faked
    await _gcs_over(storage, tmp_path).delete_tree("projects/p1/")
    assert storage.objects == {}, f"every object must be gone, got {list(storage.objects)}"
