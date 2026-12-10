"""Hosted commands through the installed CLI entry point."""

import json
import threading
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from typer.testing import CliRunner

from pscore import remote_login
from pscore import remote_session as session
from pscore.cli import app

pytestmark = pytest.mark.component


def test_fresh_context_and_login_help(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    runner = CliRunner()
    status = runner.invoke(app, ["auth", "status"])
    assert status.exit_code == 0, status.output
    assert "local" in status.output
    assert "--host" in runner.invoke(app, ["login", "--help"]).output


def test_connected_score_run_gets_quote_then_starts_one_job(tmp_path, monkeypatch):

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    host = "https://example.test"
    with session.lock():
        session.save({"active": host, "hosts": {host: {"key": "terminal", "org": "one", "project": "demo"}}})
    monkeypatch.setattr(session, "token", lambda *_: "private")
    paths = []

    def send(origin, method, path, **options):
        assert origin == host
        assert method == "POST"
        assert options["token"] == "private"
        assert options["json"]["judge_id"] == "judge_demo"
        paths.append(path)
        if path.endswith("quote"):
            assert options["json"]["scorecard_ids"] == ["card_demo"]
            return httpx.Response(200, json={"id": "quote", "maximum": 2, "shortfall": 0})
        assert options["json"]["quote_id"] == "quote"
        return httpx.Response(201, json={"id": "run_demo", "job": {"id": "job_demo"}})

    monkeypatch.setattr(session, "request", send)
    result = CliRunner().invoke(
        app,
        [
            "score",
            "run",
            "--card",
            "card_demo",
            "--url",
            "https://product.example",
            "--max-scores",
            "2",
            "--judge",
            "judge_demo",
            "--output",
            "json",
        ],
    )
    assert result.exit_code == 0, result.output
    assert paths == ["/api/projects/demo/billing/quote", "/api/projects/demo/score-runs"]
    assert "job_demo" in result.stdout
    conflicting = CliRunner().invoke(
        app,
        [
            "score",
            "run",
            "--card",
            "card_demo",
            "--url",
            "https://product.example",
            "--quote-id",
            "quote",
            "--max-scores",
            "0",
        ],
    )
    assert conflicting.exit_code != 0
    assert len(paths) == 2


@pytest.mark.network
def test_browser_callback_and_subsequent_commands_share_only_keychain_secrets(tmp_path, monkeypatch):

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    credentials = {}
    monkeypatch.setattr(session.keyring, "set_password", lambda service, key, value: credentials.update({key: value}))
    monkeypatch.setattr(session.keyring, "get_password", lambda service, key: credentials[key])
    monkeypatch.setattr(session.keyring, "delete_password", lambda service, key: credentials.pop(key))
    callbacks = []

    def launch(url):
        fields = parse_qs(urlsplit(url).query)

        def callback():
            reply = httpx.get(
                f"http://127.0.0.1:{fields['port'][0]}/callback",
                params={"state": fields["state"][0], "code": "single-use"},
                trust_env=False,
            )
            callbacks.append(reply.status_code)

        thread = threading.Thread(target=callback)
        thread.start()
        return True

    monkeypatch.setattr(remote_login.webbrowser, "open", launch)

    def send(host, method, path, **kwargs):
        if path == "/api/cli/exchange":
            assert kwargs["json"]["code"] == "single-use"
            return httpx.Response(
                200, json={"access_token": "pscli.sid.secret", "refresh_token": "private-refresh", "expires_in": 600}
            )
        if path == "/api/cli/disconnect":
            assert kwargs["json"] == {"refresh_token": "private-refresh"}
            return httpx.Response(204)
        assert kwargs["token"] == "pscli.sid.secret"
        if path == "/api/me":
            return httpx.Response(200, json={"uid": "u", "email": "user@example.test", "orgs": [{"id": "org_one"}]})
        assert path == "/api/orgs/org_one/projects"
        return httpx.Response(200, json=[{"id": "p", "name": "Pricing"}])

    monkeypatch.setattr(session, "request", send)
    runner = CliRunner()
    logged_in = runner.invoke(app, ["login"])
    assert logged_in.exit_code == 0, logged_in.output
    assert "private-refresh" not in (session.directory() / "contexts.json").read_text()
    assert json.loads(runner.invoke(app, ["project", "list", "--output", "json"]).stdout)[0]["name"] == "Pricing"
    assert runner.invoke(app, ["logout"]).exit_code == 0
    assert callbacks == [200]
    assert not credentials
    assert session.config()["active"] == "local"


def test_logout_erases_a_session_already_revoked_from_the_web(tmp_path, monkeypatch):

    host = "https://example.test"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with session.lock():
        session.save({"active": host, "hosts": {host: {"key": "original", "uid": "me"}}})
    monkeypatch.setattr(session, "stored_pair", lambda *_: {"refresh_token": "revoked"})
    monkeypatch.setattr(session.httpx, "request", lambda *_a, **_k: httpx.Response(204))
    removed = []
    monkeypatch.setattr(session.keyring, "delete_password", lambda service, key: removed.append(key))
    result = CliRunner().invoke(app, ["logout"])
    assert result.exit_code == 0, result.output
    assert session.config()["active"] == "local"
    assert removed == ["original"]


def test_show_downloads_evidence_and_keeps_report_on_stdout(tmp_path, monkeypatch):
    host = "https://example.test"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with session.lock():
        session.save({"active": host, "hosts": {host: {"key": "k", "project": "p"}}})
    monkeypatch.setattr(session, "token", lambda *_: "private")

    def send(origin, method, path, **unused):
        if path.endswith("/evidence/pdf"):
            return httpx.Response(200, content=b"pdf")
        assert path == "/api/projects/p/score-runs/run_demo"
        return httpx.Response(200, json={"id": "run_demo", "capture": {"id": "evidence"}})

    monkeypatch.setattr(session, "request", send)
    dest = tmp_path / "evidence.pdf"
    result = CliRunner().invoke(app, ["score", "show", "run_demo", "--evidence-out", str(dest), "--output", "json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["id"] == "run_demo"
    assert dest.read_bytes() == b"pdf"


def test_context_rejects_a_project_in_a_different_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    host = "https://example.test"
    with session.lock():
        session.save({"active": "local", "hosts": {host: {"key": "k", "org": "first", "project": None}}})
    monkeypatch.setattr(session, "token", lambda *_: "private")
    monkeypatch.setattr(session, "request", lambda *a, **kw: httpx.Response(200, json={"id": "project", "org_id": "second"}))
    result = CliRunner().invoke(app, ["context", "use", host, "--project", "project"])
    assert result.exit_code != 0
    assert session.config()["active"] == "local"


def test_document_upload_preserves_reserved_version_after_interruption(tmp_path, monkeypatch):

    host = "https://example.test"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with session.lock():
        session.save({"active": host, "hosts": {host: {"key": "k", "project": "p"}}})
    monkeypatch.setattr(session, "token", lambda *_: "private")
    identifier = str(uuid4())
    document = tmp_path / "draft.txt"
    document.write_text("Pricing")
    writes = []

    def send(_host, method, path, **options):
        if path.endswith("/documents"):
            assert options["headers"]["Idempotency-Key"] == identifier
            return httpx.Response(201, json={"id": "cap_demo", "upload_url": None})
        if path.endswith("/content"):
            writes.append(options["content"])
            return httpx.Response(204)
        return httpx.Response(200, json={"id": "cap_demo", "state": "ready" if writes else "waiting"})

    monkeypatch.setattr(session, "request", send)
    args = ["document", "upload", str(document), "--request-id", identifier]
    for _ in range(2):
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 0, result.output
    assert writes == [b"Pricing"]
