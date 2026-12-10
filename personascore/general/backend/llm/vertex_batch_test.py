"""A worker can resume a Vertex job after a crash and consume only its own final result shards."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from google.genai import types

from personascore.general.backend.config import Settings
from personascore.general.backend.llm.vertex_batch import BatchManifest, VertexGradingBatch
from personascore.ontology.backend.scope import ProjectScope

pytestmark = pytest.mark.unit


def _batch(monkeypatch):
    """Build the production adapter with a private in-memory bucket and scheduler boundary."""
    files = AsyncMock()
    files.bucket = "private"
    batches = AsyncMock()
    client = SimpleNamespace(aio=SimpleNamespace(batches=batches))
    module = "personascore.general.backend.llm.vertex_batch"
    monkeypatch.setattr(module + ".GcsFileStore", lambda _: files)
    monkeypatch.setattr(module + ".genai.Client", lambda **_: client)
    return (
        VertexGradingBatch(Settings(), ProjectScope("workspace_one", "proj_one"), "run_one", "claude-haiku-5-5"),
        files,
        batches,
    )


async def test_interrupted_submission_adopts_its_existing_provider_job(monkeypatch):
    batch, files, batches = _batch(monkeypatch)
    batches.list.return_value = SimpleNamespace(
        page=[types.BatchJob(name="jobs/one", display_name="pscore-run_one-claude-haiku-5-5-0")]
    )
    await batch.submit({"card-1": "{}"})
    batches.create.assert_not_awaited()
    path, raw, _ = files.put_bytes.await_args.args
    assert path == batch.manifest
    assert BatchManifest.model_validate_json(raw).expected == ["card-1"]
    assert batch.state.job == "jobs/one"


async def test_completed_partial_batch_joins_final_rows_by_id_and_records_missing_rows(monkeypatch):
    batch, files, batches = _batch(monkeypatch)
    folder = batch.prefix + "0/output/final/"
    manifest = BatchManifest(job="jobs/one", expected=["card-1", "card-2"])
    row = {"custom_id": "card-2", "status": "", "response": {"id": "msg_good"}, "request": {"pdf": "private"}}
    files.get_bytes.side_effect = [manifest.model_dump_json().encode(), json.dumps(row).encode()]
    files.list_jsonl.return_value = [folder + "incremental_predictions/one.jsonl", folder + "predictions.jsonl"]
    batches.get.return_value = types.BatchJob(
        state=types.JobState.JOB_STATE_PARTIALLY_SUCCEEDED,
        output_info=types.BatchJobOutputInfo(gcs_output_directory="gs://private/" + folder),
    )
    assert await batch.ready()
    assert batch.state.round == 1 and batch.state.job is None
    assert batch.state.results["card-1"].status
    assert batch.state.results["card-2"].response == {"id": "msg_good"}
    assert "private" not in batch.state.model_dump_json()
    assert files.get_bytes.await_count == 2


async def test_worker_rejects_output_outside_the_current_run(monkeypatch):
    batch, files, batches = _batch(monkeypatch)
    files.get_bytes.return_value = BatchManifest(job="jobs/one", expected=["card-1"]).model_dump_json().encode()
    batches.get.return_value = types.BatchJob(
        state=types.JobState.JOB_STATE_SUCCEEDED,
        output_info=types.BatchJobOutputInfo(gcs_output_directory="gs://private/another-run/"),
    )
    with pytest.raises(ValueError, match="unexpected grading output location"):
        await batch.ready()
    files.list_jsonl.assert_not_awaited()
