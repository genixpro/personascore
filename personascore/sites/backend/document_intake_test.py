"""Project-scoped document preparation, independent of model or conversion providers."""

import pytest

from personascore.general.backend.store.store_testing import SCOPE
from personascore.sites.backend.document_intake import UploadSpec, issue_upload


@pytest.mark.record_store
@pytest.mark.component
async def test_upload_is_bound_to_filename_size_and_project(store, files):
    session = await issue_upload(UploadSpec(filename="Pricing.docx", size=120, sha256="a" * 64), SCOPE, store, files, None)
    assert session.document_id.startswith("doc_")
    row = await store.documents.get(SCOPE, session.document_id)
    assert row and row.filename == "Pricing.docx" and row.size == 120
    assert row.state == "waiting" and session.upload_url is None


@pytest.mark.record_store
@pytest.mark.integration
async def test_upload_through_scoring_retains_one_private_version(store, files, project, monkeypatch, tmp_path, queue):
    import hashlib
    from uuid import uuid4

    from personascore.general.backend.api.client_testing import OTHER_USER, api_client
    from personascore.general.backend.store import LocalFileStore
    from personascore.general.backend.store.store_testing import scorecard
    from personascore.sites.backend import document_intake as intake

    staging = LocalFileStore(tmp_path / "unscanned")
    monkeypatch.setattr(intake, "Store", lambda: store)
    monkeypatch.setattr(intake, "quarantine", lambda: staging)
    monkeypatch.setattr(intake, "get_files", lambda: files)
    original = b"Quarterly results"
    releases = []

    async def prepare(content, suffix):
        releases.append((content, suffix))
        return intake.Rendered(pdf=b"visual evidence", cover=b"cover", pages=2)

    monkeypatch.setattr(intake, "render", prepare)
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    root = f"/api/projects/{project.id}"
    docs = root + "/documents"
    spec = {"filename": "Quarterly.txt", "size": len(original), "sha256": hashlib.sha256(original).hexdigest()}
    headers = {"Idempotency-Key": str(uuid4())}
    async with api_client(store, monkeypatch, files=files, staging=staging) as client:
        first = await client.post(docs, json=spec, headers=headers)
        assert first.status_code == 200, first.text
        document_id = first.json()["document_id"]
        assert (await client.post(docs, json=spec, headers=headers)).json()["document_id"] == document_id
        assert (await client.post(docs, json={**spec, "size": 1}, headers=headers)).status_code == 409
        at = f"{docs}/{document_id}"
        assert (await client.get(at + "/original")).status_code == 404
        assert (await client.post(at + "/complete")).status_code == 409
        assert (await client.post(at + "/transfer", json={**spec, "filename": "Another.txt"})).status_code == 409
        assert (await client.post(at + "/transfer", json=spec)).json()["document_id"] == document_id
        assert (await client.put(at + "/content", content=original + b"x")).status_code == 413
        assert (await client.put(at + "/content", content=original[:-1])).status_code == 422
        assert (await client.put(at + "/content", content=original)).status_code == 204
        assert (await client.post(at + "/complete")).json()["state"] == "preparing"
        assert (await client.post(at + "/complete")).json()["state"] == "preparing"
        assert (await client.put(at + "/content", content=original)).status_code == 409
        await intake.prepare_upload(SCOPE.workspace_id, SCOPE.project_id, document_id)
        await intake.prepare_upload(SCOPE.workspace_id, SCOPE.project_id, document_id)
        assert releases == [(original, ".txt")]
        prepared = (await client.get(at)).json()
        assert prepared["page_count"] == 2
        evidence_id = prepared["evidence_id"]
        assert evidence_id != prepared["document_id"]
        assert (await client.get(at + "/cover")).content == b"cover"
        retrieved = await client.get(at + "/original")
        assert retrieved.content == original and "attachment" in retrieved.headers["content-disposition"]
        assert (await client.get(f"{root}/scoring-evidence/{evidence_id}/pdf")).content == b"visual evidence"
        bad = await client.post(
            root + "/score-runs",
            json={
                "scoring_input": {"kind": "document", "document_id": document_id, "url": "https://example.org"},
                "scorecard_revision_ids": ["card_1"],
            },
        )
        assert bad.status_code == 422
        run = await client.post(
            root + "/score-runs",
            json={"scoring_input": {"kind": "document", "document_id": document_id}, "scorecard_revision_ids": ["card_1"]},
        )
        assert run.status_code == 201, run.text
        rid = run.json()["id"]
        assert run.json()["has_cover"] and run.json()["scoring_input"]["filename"] == spec["filename"]
        assert (await client.get(f"{root}/score-runs/{rid}/cover")).content == b"cover"

    async with api_client(store, monkeypatch, user=OTHER_USER, files=files) as outsider:
        for path in (at, at + "/original", at + "/cover", f"{root}/score-runs/{rid}/cover"):
            assert (await outsider.get(path)).status_code == 404


@pytest.mark.record_store
@pytest.mark.integration
async def test_scanner_rejection_never_publishes_original(store, files, monkeypatch, tmp_path):
    import hashlib

    from personascore.general.backend.store import LocalFileStore
    from personascore.sites.backend import document_intake as intake

    staging = LocalFileStore(tmp_path / "raw")
    data = b"rejected input"
    row = await issue_upload(
        UploadSpec(filename="draft.txt", size=len(data), sha256=hashlib.sha256(data).hexdigest()),
        SCOPE,
        store,
        staging,
        None,
    )
    path = intake.object_path(SCOPE, row.document_id)
    await staging.put_bytes(path, data)
    await store.documents.preparing(SCOPE, row.document_id, None)

    async def reject(*_):
        raise ValueError("Document failed its scan.")

    monkeypatch.setattr(intake, "Store", lambda: store)
    monkeypatch.setattr(intake, "quarantine", lambda: staging)
    monkeypatch.setattr(intake, "get_files", lambda: files)
    monkeypatch.setattr(intake, "render", reject)
    await intake.prepare_upload(SCOPE.workspace_id, SCOPE.project_id, row.document_id)
    failed = await intake.lookup(SCOPE, row.document_id, store)
    assert failed.state == "failed" and failed.detail == "Document failed its scan."
    assert await store.scoring_evidence.get(SCOPE, intake.evidence_id_for_document(row.document_id)) is None
    assert not await staging.exists(path)


@pytest.mark.integration
@pytest.mark.record_store
async def test_expiration_deletes_only_unreferenced_project_evidence(store, files, monkeypatch, tmp_path):
    from datetime import timedelta

    from personascore.general.backend.store import LocalFileStore
    from personascore.general.backend.store.documents import Document
    from personascore.ontology.backend import now
    from personascore.sites.backend import document_maintenance as maintenance
    from personascore.sites.backend.capture import scoring_evidence_folder
    from personascore.sites.backend.document_intake import object_path

    raw = LocalFileStore(tmp_path / "raw")
    monkeypatch.setattr(maintenance, "Store", lambda: store)
    monkeypatch.setattr(maintenance, "get_files", lambda: files)
    monkeypatch.setattr(maintenance, "quarantine", lambda: raw)
    old = Document(
        id="doc_1234567890abcdef",
        workspace_id=SCOPE.workspace_id,
        project_id=SCOPE.project_id,
        filename="orphan.txt",
        size=1,
        sha256="a" * 64,
        state="ready",
        created_at=now() - timedelta(days=3),
    )
    await store.documents.insert(SCOPE, old)
    path = scoring_evidence_folder(SCOPE, maintenance.evidence_id_for_document(old.id)) + "original"
    await raw.put_bytes(object_path(SCOPE, old.id), b"x")
    await files.put_bytes(path, b"x")
    await maintenance.maintain_uploads()
    assert await store.documents.get(SCOPE, old.id) is None and not await files.exists(path)
    assert not await raw.exists(object_path(SCOPE, old.id))


@pytest.mark.integration
@pytest.mark.record_store
async def test_history_backfill_uses_only_retained_pdf(store, files, monkeypatch):
    from personascore.general.backend.store.store_testing import capture, score_run
    from personascore.sites.backend import document_maintenance as maintenance

    monkeypatch.setattr(maintenance, "Store", lambda: store)
    monkeypatch.setattr(maintenance, "get_files", lambda: files)

    def render(pdf):
        assert pdf == b"stored PDF"
        return b"first-page image"

    monkeypatch.setattr(maintenance, "pdf_cover", render)
    await store.scoring_evidence.insert(SCOPE, capture("evd_old", pdf_path="retained"))
    await store.scoring_evidence.insert(SCOPE, capture("evd_missing", pdf_path="lost"))
    await store.score_runs.insert(SCOPE, score_run("run_old", evidence_id="evd_old"))
    await files.put_bytes("retained", b"stored PDF")
    await maintenance.backfill_covers()
    await maintenance.backfill_covers()
    assert not await store.scoring_evidence.missing_covers()
    assert (await store.score_runs.get(SCOPE, "run_old")).has_cover
    assert await files.get_bytes((await store.scoring_evidence.get(SCOPE, "evd_old")).cover_path) == b"first-page image"
    assert (await store.scoring_evidence.get(SCOPE, "evd_missing")).cover_path is None


@pytest.mark.integration
@pytest.mark.record_store
async def test_agent_handoff_binds_the_first_file_only(store, files, project, monkeypatch):
    from uuid import uuid4

    from personascore.general.backend.api.client_testing import api_client

    docs = f"/api/projects/{project.id}/documents"
    headers = {"Idempotency-Key": str(uuid4())}
    async with api_client(store, monkeypatch, staging=files) as client:
        first = await client.post(docs + "/handoff", headers=headers)
        assert first.status_code == 200, first.text
        assert (await client.post(docs + "/handoff", headers=headers)).json() == first.json()
        document_id = first.json()["document_id"]
        assert first.json()["browser_url"].endswith("?upload=" + document_id)
        spec = {"filename": "draft.pdf", "size": 5, "sha256": "a" * 64}
        dest = f"{docs}/{document_id}/transfer"
        assert (await client.post(dest, json=spec)).json()["document_id"] == document_id
        assert (await client.post(dest, json={**spec, "sha256": "b" * 64})).status_code == 409


@pytest.mark.unit
@pytest.mark.parametrize(("cloud", "status"), [(True, 200), (False, 200), (True, 422), (True, 503)])
async def test_worker_authenticates_cloud_renderer_and_distinguishes_failed_files(monkeypatch, cloud, status):
    from types import SimpleNamespace

    import httpx

    from personascore.sites.backend import document_intake as intake

    settings = SimpleNamespace(
        runtime_environment="cloud" if cloud else "local",
        document_origin="https://private.example" if cloud else None,
        local_document_port=8091,
    )
    monkeypatch.setattr(intake, "get_settings", lambda: settings)

    async def token(origin):
        assert origin == settings.document_origin
        return "identity"

    monkeypatch.setattr(intake, "identity_token", token)
    rendered = intake.Rendered(pdf=b"pdf", cover=b"cover", pages=1)

    def reply(request):
        assert request.content == b"draft" and request.url.params["suffix"] == ".txt"
        assert request.headers.get("Authorization") == ("Bearer identity" if cloud else None)
        return httpx.Response(status, json=rendered.model_dump(mode="json"))

    client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client)
    if status == 200:
        assert await intake.render(b"draft", ".txt") == rendered
    else:
        with pytest.raises(ValueError if status == 422 else httpx.HTTPStatusError):
            await intake.render(b"draft", ".txt")


@pytest.mark.unit
def test_staging_is_separate_from_released_evidence(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from fastapi import HTTPException

    from personascore.sites.backend import document_intake as intake

    settings = SimpleNamespace(
        artifact_store_backend="local",
        artifact_store_root=str(tmp_path),
        gcs_bucket="artifacts",
        quarantine_bucket="artifacts",
    )
    monkeypatch.setattr(intake, "get_settings", lambda: settings)
    intake.quarantine.cache_clear()
    local = intake.quarantine()
    assert isinstance(local, intake.LocalFileStore) and local.root == tmp_path / ".quarantine"
    intake.quarantine.cache_clear()
    settings.artifact_store_backend = "gcs"
    with pytest.raises(HTTPException) as err:
        intake.quarantine()
    assert err.value.status_code == 503
    settings.quarantine_bucket = "raw"
    remote = intake.quarantine()
    assert isinstance(remote, intake.GcsFileStore) and remote.bucket == "raw"
    intake.quarantine.cache_clear()


@pytest.mark.component
@pytest.mark.record_store
async def test_installed_cli_uses_the_shared_scan_and_evidence_store(store, files, tmp_path, monkeypatch):
    from personascore.general.backend.store.files import LocalFileStore
    from personascore.sites.backend import document_intake as intake

    staging = LocalFileStore(tmp_path / "quarantine")
    monkeypatch.setattr(intake, "quarantine", lambda: staging)
    monkeypatch.setattr(intake, "Store", lambda: store)
    monkeypatch.setattr(intake, "get_files", lambda: files)

    async def render(data, suffix):
        assert suffix == ".txt" and data == b"source"
        return intake.Rendered(pdf=b"pages", cover=b"thumb", pages=1)

    monkeypatch.setattr(intake, "render", render)
    source = tmp_path / "draft.txt"
    source.write_bytes(b"source")
    prepared = await intake.prepare_installed(source, SCOPE, store)
    assert prepared.url is None and prepared.viewport is None
    assert prepared.document_id is not None
    assert await files.get_bytes(intake.document_original_path(SCOPE, prepared.document_id)) == b"source"
    assert (await store.documents.get(SCOPE, prepared.document_id)).state == "ready"


@pytest.mark.component
@pytest.mark.record_store
async def test_installed_cli_joins_an_existing_preparation(store, files, tmp_path, monkeypatch):
    from personascore.general.backend.store.store_testing import capture
    from personascore.sites.backend import document_intake as intake

    monkeypatch.setattr(intake, "quarantine", lambda: files)
    calls = []

    async def delivered(owner, scope, document_id):
        calls.append(document_id)
        if len(calls) == 2:
            await owner.scoring_evidence.insert(
                scope,
                capture(
                    intake.evidence_id_for_document(document_id),
                    document_id=document_id,
                    url=None,
                    viewport=None,
                    final_url=None,
                ),
            )
            await owner.documents.transition(scope, document_id, "preparing", "ready", page_count=1)

    monkeypatch.setattr(intake, "_prepare_reserved", delivered)
    draft = tmp_path / "draft.txt"
    draft.write_text("draft")
    result = await intake.prepare_installed(draft, SCOPE, store)
    assert calls == [result.document_id, result.document_id]
