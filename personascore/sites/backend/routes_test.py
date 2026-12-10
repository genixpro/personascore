"""The sites API over HTTP: a capture's PDF is served to members of its project and to nobody else."""

from __future__ import annotations

import pytest

from personascore.conftest import PROJECT_ID
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.store import LocalFileStore, Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, capture
from personascore.ontology.backend.enums import CaptureOutcome

pytestmark = [pytest.mark.record_store, pytest.mark.component]

URL = f"/api/projects/{PROJECT_ID}/scoring-evidence"
PDF = b"%PDF-1.7 the frames"


async def _stored(store: Store, files: LocalFileStore) -> str:
    """A capture in the test project with its PDF in the file store; returns its id."""
    cap = capture("evd_1")
    assert cap.pdf_path is not None
    await files.put_bytes(cap.pdf_path, PDF, "application/pdf")
    await store.scoring_evidence.insert(SCOPE, cap)
    return cap.id


async def test_a_member_gets_the_capture_s_pdf(
    store: Store, files: LocalFileStore, project: Project, monkeypatch: pytest.MonkeyPatch
):
    evidence_id = await _stored(store, files)
    async with api_client(store, monkeypatch, files=files) as client:
        got = await client.get(f"{URL}/{evidence_id}/pdf")
    assert got.status_code == 200
    assert got.content == PDF
    assert got.headers["content-type"] == "application/pdf"
    assert got.headers["cache-control"].startswith("private"), "one tenant's file is never cached by a shared proxy"


async def test_a_capture_without_a_pdf_or_that_does_not_exist_is_a_404(
    store: Store, files: LocalFileStore, project: Project, monkeypatch: pytest.MonkeyPatch
):
    blocked = capture(
        "evd_blocked", outcome=CaptureOutcome.blocked, detail="HTTP 403.", pdf_path=None, text_path=None, page_count=0
    )
    await store.scoring_evidence.insert(SCOPE, blocked)
    async with api_client(store, monkeypatch, files=files) as client:
        assert (await client.get(f"{URL}/evd_blocked/pdf")).status_code == 404
        assert (await client.get(f"{URL}/evd_missing/pdf")).status_code == 404


async def test_another_user_cannot_fetch_the_capture(
    store: Store, files: LocalFileStore, project: Project, monkeypatch: pytest.MonkeyPatch
):
    evidence_id = await _stored(store, files)
    async with api_client(store, monkeypatch, user=OTHER_USER, files=files) as client:
        refused = await client.get(f"{URL}/{evidence_id}/pdf")
        missing = await client.get("/api/projects/proj_missing/scoring-evidence/evd_1/pdf")
    assert refused.status_code == 404
    assert refused.json() == missing.json()
    assert PDF not in refused.content


async def test_a_capture_of_another_project_is_not_served_through_this_one(
    store: Store, files: LocalFileStore, project: Project, monkeypatch: pytest.MonkeyPatch
):
    sibling = Project(id="proj_sibling", workspace_id=project.workspace_id, name="Sibling", created_by=project.created_by)
    await store.projects.insert(sibling.scope.workspace, sibling)
    theirs = capture("evd_theirs", project_id="proj_sibling")
    assert theirs.pdf_path is not None
    await files.put_bytes(theirs.pdf_path, PDF, "application/pdf")
    await store.scoring_evidence.insert(sibling.scope, theirs)
    async with api_client(store, monkeypatch, files=files) as client:
        assert (await client.get(f"{URL}/evd_theirs/pdf")).status_code == 404
