"""OpenAI Batch resumes uploaded PDFs and input files and accounts for incomplete provider results."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from personascore.general.backend.config import Settings
from personascore.general.backend.llm.openai_batch import OpenAIGradingBatch
from personascore.general.backend.llm.vertex_batch import BatchManifest
from personascore.ontology.backend.scope import ProjectScope

pytestmark = pytest.mark.unit


def _worker(monkeypatch):
    """Inject an SDK double and a private object store."""
    client, files = AsyncMock(), AsyncMock()
    module = "personascore.general.backend.llm.openai_batch"
    monkeypatch.setattr(module + ".AsyncOpenAI", lambda **_: client)
    monkeypatch.setattr(module + ".GcsFileStore", lambda _: files)
    files.exists.return_value = False
    worker = OpenAIGradingBatch(
        Settings(gcp_project="test-project"), ProjectScope("workspace_one", "proj_one"), "run_one", "gpt-6-luna"
    )
    return worker, client, files


async def test_pdf_is_uploaded_once_and_batch_submission_has_one_responses_row_per_slot(monkeypatch):
    worker, client, files = _worker(monkeypatch)
    client.files.create.side_effect = [SimpleNamespace(id="file-pdf"), SimpleNamespace(id="file-input")]
    assert await worker.ready()
    assert (await worker.document(b"PDF")).file_id == (await worker.document(b"PDF")).file_id == "file-pdf"
    client.batches.create.return_value = SimpleNamespace(id="batch-one")
    await worker.submit({"slot-1": '{"model":"gpt-6-luna"}', "slot-2": '{"model":"gpt-6-luna"}'})
    rows = [json.loads(line) for line in client.files.create.await_args.kwargs["file"][1].splitlines()]
    assert [(r["custom_id"], r["url"]) for r in rows] == [("slot-1", "/v1/responses"), ("slot-2", "/v1/responses")]
    assert client.batches.create.await_args.kwargs["input_file_id"] == "file-input"
    assert BatchManifest.model_validate_json(files.put_bytes.await_args.args[1]).job == "batch-one"
    await worker.close()


async def test_interrupted_openai_submission_adopts_batch_with_same_input_file(monkeypatch):
    worker, client, _ = _worker(monkeypatch)
    worker.state = BatchManifest(input_file="file-input", expected=["slot-1"])

    async def batches(**_):
        yield SimpleNamespace(input_file_id="file-input", id="existing")

    client.batches.list = batches
    await worker.submit({"slot-1": "{}"})
    assert worker.state.job == "existing"
    client.files.create.assert_not_awaited()
    client.batches.create.assert_not_awaited()


async def test_expired_batch_preserves_completed_slots_and_marks_only_missing_or_failed_for_retry(monkeypatch):
    worker, client, files = _worker(monkeypatch)
    manifest = BatchManifest(job="batch-one", input_file="file-input", expected=["a", "b", "c"])
    files.exists.return_value = True
    files.get_bytes.return_value = manifest.model_dump_json().encode()
    client.batches.retrieve.return_value = SimpleNamespace(status="in_progress")
    assert not await worker.ready()
    client.batches.retrieve.return_value = SimpleNamespace(status="expired", output_file_id="out", error_file_id="err")
    client.files.content.side_effect = [
        SimpleNamespace(content=b'{"custom_id":"c","response":{"status_code":200,"body":{"id":"resp_c"}}}'),
        SimpleNamespace(content=b'{"custom_id":"b","error":{"code":"batch_expired"}}'),
    ]
    assert await worker.ready()
    assert worker.state.results["c"].response == {"id": "resp_c"}
    assert worker.state.results["a"].status and worker.state.results["b"].status
    assert not worker.state.job and worker.state.round == 1
