"""Exercise the isolation boundary with a loopback scanner double and offline HTTP."""

from contextlib import nullcontext
from io import BytesIO

import httpx
import pytest

from personascore.sites.backend import document_events as events
from personascore.sites.backend import document_service as service
from personascore.sites.backend.document_intake import Rendered

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("reply", "error"), [(b"stream: OK\0", None), (b"stream: test FOUND\0", ValueError), (b"stream: ERROR\0", RuntimeError)]
)
def test_scanner_requires_explicit_clean_verdict(monkeypatch, reply, error):
    chunks = []

    class Scanner:
        def sendall(self, data):
            chunks.append(data)

        def makefile(self, mode):
            return BytesIO(reply)

    monkeypatch.setattr(service.socket, "create_connection", lambda *a, **k: nullcontext(Scanner()))
    with pytest.raises(error) if error else nullcontext():
        service._scan(b"x" * 65537)
    assert chunks[0] == b"zINSTREAM\0" and chunks[-1] == bytes(4)
    assert chunks[1][:4] == bytes.fromhex("00010000") and chunks[2] == b"\0\0\0\1x"


async def test_service_bounds_input_and_rejects_unsafe_documents(monkeypatch):
    monkeypatch.setattr(service, "MAX_BYTES", 10)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service.app), base_url="http://test") as client:
        assert (await client.post("/prepare?suffix=.exe", content=b"x")).status_code == 422
        assert (await client.post("/prepare?suffix=.txt", content=b"x" * 11)).status_code == 413

        def reject(*args):
            raise ValueError("Unreadable")

        monkeypatch.setattr(service, "_prepare", reject)
        assert (await client.post("/prepare?suffix=.txt", content=b"ok")).status_code == 422
        monkeypatch.setattr(service, "_prepare", lambda *args: Rendered(pdf=b"pdf", cover=b"img", pages=1))
        response = await client.post("/prepare?suffix=.txt", content=b"ok")
        assert Rendered.model_validate(response.json()).cover == b"img"


async def test_only_matching_finalized_event_queues_project_document(monkeypatch):
    from types import SimpleNamespace

    from fastapi import HTTPException

    calls = []
    monkeypatch.setattr(events, "get_settings", lambda: SimpleNamespace(quarantine_bucket="quarantine"))
    monkeypatch.setattr(events, "Store", object)
    monkeypatch.setattr(events, "quarantine", object)

    async def queue(document_id, scope, *args, expected_generation):
        assert expected_generation == "123"
        calls.append((document_id, scope.project_id))
        raise HTTPException(410)

    monkeypatch.setattr(events, "queue_preparation", queue)
    document_id = "doc_" + "1" * 16
    event = events.Finalized(
        bucket="quarantine",
        name=f"workspaces/workspace_demo/projects/proj_demo/uploads/{document_id}/original",
        generation="123",
    )
    finalized = "google.cloud.storage.object.v1.finalized"
    for payload, kind in [(event, "other"), (event.model_copy(update={"bucket": "other"}), finalized), (event, finalized)]:
        assert (await events.finalized(payload, kind)).status_code == 204
    assert calls == [(document_id, "proj_demo")]


@pytest.mark.parametrize(
    ("code", "pdf", "expected"),
    [(200, b"pdf", None), (415, b"", ValueError), (200, b"oversized", ValueError), (503, b"", httpx.HTTPStatusError)],
)
def test_sidecar_bounds_output_and_classifies_failures(monkeypatch, tmp_path, code, pdf, expected):
    source = tmp_path / "draft.txt"
    source.write_bytes(b"draft")
    monkeypatch.setattr(service, "MAX_BYTES", 4)

    def response(method, url, *, files, **kwargs):
        assert url.startswith("http://127.0.0.1:") and files["files"][1].read() == b"draft"
        return nullcontext(httpx.Response(code, content=pdf, request=httpx.Request(method, url)))

    monkeypatch.setattr(httpx, "stream", response)
    with pytest.raises(expected) if expected else nullcontext():
        assert service.SidecarOfficeRenderer().convert(source) == b"pdf"


def test_service_scans_before_conversion_and_removes_work_directory(monkeypatch):
    from personascore.sites.backend.documents import PreparedDocument

    sequenced = []
    monkeypatch.setattr(service, "_scan", sequenced.append)

    def convert(path, adapter):
        assert isinstance(adapter, service.SidecarOfficeRenderer)
        assert sequenced == [path.read_bytes()]
        sequenced.append(path)
        return PreparedDocument(b"draft", b"pages", b"cover", 1)

    monkeypatch.setattr(service, "prepare_document", convert)
    result = service._prepare(b"draft", ".txt")
    assert result.pages == 1 and not sequenced[-1].exists()
