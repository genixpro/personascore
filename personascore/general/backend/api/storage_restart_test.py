"""Reopen the configured installation through the API, worker and local CLI entry points."""

import asyncio
import json
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from personascore.general.backend.api.app import create_app
from personascore.general.backend.config import REPO_ROOT, get_settings
from personascore.general.backend.store import Store, close_clients, get_files
from personascore.general.backend.store.store_testing import scorecard
from personascore.ontology.backend.scope import WorkspaceScope
from personascore.scorecards.backend.grading import Finding
from personascore.scorecards.backend.grading_testing import replying_with_findings
from personascore.scorecards.backend.runs import Workbench, execute_run, start_run
from personascore.sites.backend.capture_testing import FakeCapturer, captured

pytestmark = [pytest.mark.integration, pytest.mark.record_store, pytest.mark.subprocess, pytest.mark.slow]

PDF = b"%PDF-1.7 Offline evidence"


async def _grade_project(workspace: str, project_id: str) -> str:
    """Execute the worker's scoring and event writes with an offline provider and capture."""
    store = Store()
    try:
        project = await store.projects.get(WorkspaceScope(workspace), project_id)
        assert project is not None
        scope = project.scope
        card = await store.scorecards.insert(scope, scorecard(workspace_id=workspace, project_id=project_id))
        findings = [
            Finding(criterion=c.id, score=68, page=1, evidence="Visible evidence", improvement="Add a result")
            for c in card.criteria
        ]
        settings = get_settings()
        run, _ = await start_run(
            store, settings, project, project.created_by, "https://example.org", scorecard_revision_ids=[card.id]
        )
        bench = Workbench(
            store, get_files(), replying_with_findings(findings, store=store), FakeCapturer(captured(pdf=PDF)), settings
        )
        await execute_run(bench, scope, run.id)
        assert any("score_runs" in event["topics"] for event in await store.events.since(project_id, 0, 100))
        return run.id
    finally:
        await close_clients()


def test_api_cli_and_worker_reopen_shared_data(installation_environment, monkeypatch, tmp_path):
    """A stopped API's project is readable by the CLI, the worker, and a restarted API."""
    for name, value in installation_environment.items():
        monkeypatch.setenv(name, value)
    # The CLI prefers a saved login. Without this, a signed-in developer's test run would reach the hosted app.
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("AUTH_DEV_USER", "shared@example.com")
    monkeypatch.setenv("RUNTIME_ENVIRONMENT", "local")
    monkeypatch.setenv("ARTIFACT_STORE_BACKEND", "local")
    monkeypatch.setenv("ARTIFACT_STORE_ROOT", str(tmp_path / "files"))
    get_settings.cache_clear()
    get_files.cache_clear()
    try:
        with TestClient(create_app(), base_url="http://localhost") as client:
            assert client.get("/api/ready").status_code == 200
            workspace = client.get("/api/me").json()["workspaces"][0]["id"]
            created = client.post(f"/api/workspaces/{workspace}/projects", json={"name": "Before restart"})
            assert created.status_code == 201, created.text
            project_id = created.json()["id"]

        listing = subprocess.run(  # noqa: S603 - fixed checkout executable, no shell
            [str(REPO_ROOT / "pscore"), "project", "list", "--output", "json"],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        assert project_id in {p["id"] for p in json.loads(listing.stdout)}
        brief = tmp_path / "brief.json"
        brief.write_text(json.dumps({"description": "Changed while the API was stopped."}))
        subprocess.run(  # noqa: S603 - fixed checkout executable, no shell
            [str(REPO_ROOT / "pscore"), "project", "set-product", str(brief), "--project", project_id],
            check=True,
            timeout=60,
        )
        subprocess.run([sys.executable, "-m", "personascore.general.backend.worker", "--sweep"], check=True, timeout=60)
        run = asyncio.run(_grade_project(workspace, project_id))
        evidence = tmp_path / "saved-evidence.pdf"
        cli = subprocess.run(  # noqa: S603 - fixed checkout executable, no shell
            [
                str(REPO_ROOT / "pscore"),
                "score",
                "show",
                run,
                "--project",
                project_id,
                "--output",
                "json",
                "--evidence-out",
                str(evidence),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert cli.returncode == 0, cli.stderr
        assert evidence.read_bytes() == PDF
        with TestClient(create_app(), base_url="http://localhost") as client:
            detail = client.get(f"/api/projects/{project_id}/score-runs/{run}").json()
            assert detail["evaluations"][0]["score"] == 68
            assert json.loads(cli.stdout) == detail
            capture = detail["evidence"]["id"]
            assert client.get(f"/api/projects/{project_id}/scoring-evidence/{capture}/pdf").content == PDF
            reopened = client.get(f"/api/projects/{project_id}").json()
            assert reopened["name"] == "Before restart"
            assert reopened["product"]["description"] == "Changed while the API was stopped."
    finally:
        get_files.cache_clear()
        get_settings.cache_clear()
