"""Hosted commands through the installed CLI entry point."""

import json
import threading
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from typer.testing import CliRunner

from pscore import env, remote_login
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
        session.save({"active": host, "hosts": {host: {"key": "terminal", "workspace": "one", "project": "demo"}}})
    monkeypatch.setattr(session, "token", lambda *_: "private")
    paths = []

    def send(origin, method, path, **options):
        assert origin == host
        assert method == "POST"
        assert options["token"] == "private"
        assert options["json"]["judge_id"] == "judge_demo"
        paths.append(path)
        if path.endswith("quote"):
            assert options["json"]["scorecard_revision_ids"] == ["card_demo"]
            return httpx.Response(200, json={"id": "quote", "maximum_credits": "2", "shortfall_credits": "0"})
        assert options["json"]["quote_id"] == "quote"
        return httpx.Response(201, json={"id": "run_demo", "job": {"id": "job_demo"}})

    monkeypatch.setattr(session, "request", send)
    result = CliRunner().invoke(
        app,
        [
            "score",
            "run",
            "--scorecard-revision",
            "card_demo",
            "--url",
            "https://product.example",
            "--max-credits",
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
            "--scorecard-revision",
            "card_demo",
            "--url",
            "https://product.example",
            "--quote-id",
            "quote",
            "--max-credits",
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
    threads = []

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
        threads.append(thread)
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
            return httpx.Response(
                200, json={"user_id": "u", "email": "user@example.test", "workspaces": [{"id": "workspace_one"}]}
            )
        assert path == "/api/workspaces/workspace_one/projects"
        return httpx.Response(200, json=[{"id": "p", "name": "Pricing"}])

    monkeypatch.setattr(session, "request", send)
    runner = CliRunner()
    logged_in = runner.invoke(app, ["login"])
    for thread in threads:
        thread.join(timeout=5)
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
        session.save({"active": host, "hosts": {host: {"key": "original", "user_id": "me"}}})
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
        if path.endswith("/scoring-evidence/evd_test/pdf"):
            return httpx.Response(200, content=b"pdf")
        assert path == "/api/projects/p/score-runs/run_demo"
        return httpx.Response(200, json={"id": "run_demo", "evidence": {"id": "evd_test"}})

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
        session.save({"active": "local", "hosts": {host: {"key": "k", "workspace": "first", "project": None}}})
    monkeypatch.setattr(session, "token", lambda *_: "private")
    monkeypatch.setattr(
        session, "request", lambda *a, **kw: httpx.Response(200, json={"id": "project", "workspace_id": "second"})
    )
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
            return httpx.Response(201, json={"document_id": "doc_demo", "upload_url": None})
        if path.endswith("/content"):
            writes.append(options["content"])
            return httpx.Response(204)
        return httpx.Response(200, json={"document_id": "doc_demo", "state": "ready" if writes else "waiting"})

    monkeypatch.setattr(session, "request", send)
    args = ["document", "upload", str(document), "--idempotency-key", identifier]
    for _ in range(2):
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 0, result.output
    assert writes == [b"Pricing"]


@pytest.fixture
def hosted_calls(tmp_path, monkeypatch):
    host = "https://example.test"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with session.lock():
        session.save({"active": host, "hosts": {host: {"key": "k", "workspace": "o", "project": "p"}}})
    monkeypatch.setattr(session, "token", lambda *_: "private")
    calls = []

    def refuse_local(*_args, **_kwargs):
        pytest.fail("A hosted command must not enter the local runtime.")

    monkeypatch.setattr(env, "run", refuse_local)

    def send(origin, method, path, **options):
        assert origin == host
        calls.append((method, path, options))
        if path.endswith("/billing/quote"):
            return httpx.Response(200, json={"id": "quote", "maximum_credits": "0.5", "shortfall_credits": "0"})
        return httpx.Response(201, json=[{"id": "item", "name": "Example"}])

    monkeypatch.setattr(session, "request", send)
    return calls


def test_hosted_commands_are_discoverable_before_sign_in(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    runner = CliRunner()
    help_result = runner.invoke(app, ["workspace", "--help"])
    assert help_result.exit_code == 0, help_result.output
    assert "List the workspaces" in help_result.stdout
    assert "Initialize a portable workspace" in help_result.stdout
    leaf_result = runner.invoke(app, ["workspace", "list", "--help"])
    assert leaf_result.exit_code == 0, leaf_result.output
    assert "List the workspaces" in leaf_result.stdout
    assert "--output" in leaf_result.stdout
    command_result = runner.invoke(app, ["workspace", "list"])
    assert command_result.exit_code != 0
    assert "pscore login" in command_result.stderr


@pytest.mark.parametrize("website", [[], ["https://product.example"]])
def test_project_analysis_uses_selected_hosted_project(hosted_calls, website):
    result = CliRunner().invoke(app, ["project", "analyze", *website])
    assert result.exit_code == 0, result.output
    assert len(hosted_calls) == 1
    method, path, options = hosted_calls[0]
    assert (method, path) == ("POST", "/api/projects/p/product/analysis")
    assert options["json"] == ({"url": website[0]} if website else {})


@pytest.mark.parametrize(
    ("payload", "flags", "message"),
    [
        (
            {"scoring_input": {"kind": "web", "url": "https://example.test"}, "scorecard_revision_ids": ["card_1"]},
            ["--document-id", "cap_example"],
            "Choose one scoring source",
        ),
        ({"scorecard_revision_ids": None}, ["--url", "https://example.test"], "scorecard_revision_ids must be a list"),
        ({}, ["--url", "https://example.test"], "Select at least one"),
        ({"scorecard_revision_ids": ["card_1"]}, ["--max-credits", "-1"], "non-negative"),
        (
            {"scorecard_revision_ids": ["card_1"]},
            ["--scorecard-revision", "card_1", "--scorecard-revision", "card_1"],
            "each scorecard only once",
        ),
        ({"scorecard_revision_ids": ["card_1"]}, ["--idempotency-key", str(uuid4())], "requires --file, --pdf or --html"),
    ],
)
def test_invalid_hosted_score_inputs_fail_before_api_work(tmp_path, hosted_calls, payload, flags, message):
    data = tmp_path / "request.json"
    data.write_text(json.dumps(payload))
    result = CliRunner().invoke(app, ["score", "run", "--data", str(data), *flags])
    assert result.exit_code != 0
    assert message in result.stderr, result.output
    assert not hosted_calls


def test_hosted_score_accepts_fractional_maximum(hosted_calls):
    result = CliRunner().invoke(
        app, ["score", "run", "--scorecard-revision", "card_1", "--url", "https://example.test", "--max-credits", "0.5"]
    )
    assert result.exit_code == 0, result.output
    assert [path for _, path, _ in hosted_calls] == ["/api/projects/p/billing/quote", "/api/projects/p/score-runs"]


def test_conflicting_definition_files_fail_before_issuing_write(tmp_path, hosted_calls):
    first, second = (tmp_path / name for name in ("first.yaml", "second.yaml"))
    first.write_text("name: First")
    second.write_text("name: Second")
    result = CliRunner().invoke(app, ["persona", "add", str(first), "--data", str(second)])
    assert result.exit_code != 0
    assert "Choose either a positional definition file or --data" in result.stderr
    assert not hosted_calls


def test_explicit_text_output_is_honored_with_out(tmp_path, hosted_calls):
    dest = tmp_path / "report.txt"
    result = CliRunner().invoke(app, ["project", "list", "--output", "text", "--out", str(dest)])
    assert result.exit_code == 0, result.output
    assert dest.read_text() == "item  Example\n"


@pytest.mark.parametrize(
    "flags",
    [
        ["--data", "metadata.json"],
        ["--query", "ignored=yes"],
    ],
)
def test_document_upload_rejects_options_it_cannot_apply(hosted_calls, flags):
    result = CliRunner().invoke(app, ["document", "upload", "example.pdf", *flags])
    assert result.exit_code == 2
    assert "unrecognized arguments" in result.stderr
    assert not hosted_calls


def test_binary_download_help_requires_out_and_explains_file_type(hosted_calls):
    result = CliRunner().invoke(app, ["document", "original", "--help"])
    assert result.exit_code == 0
    assert "--out FILE" in result.stdout
    assert "--output" not in result.stdout
    missing = CliRunner().invoke(app, ["document", "original", "doc_example"])
    assert missing.exit_code == 2
    assert "required" in missing.stderr
    assert "--out" in missing.stderr
    assert not hosted_calls


def test_unavailable_output_directory_is_explained_before_write(tmp_path, hosted_calls):
    destination = tmp_path / "missing" / "result.json"
    result = CliRunner().invoke(app, ["project", "create", "Example", "--out", str(destination)])
    assert result.exit_code == 2
    assert "Output directory does not exist" in result.stderr
    assert "--overwrite" not in result.stderr
    assert not hosted_calls


def test_successful_http_response_with_non_api_content_has_clear_error(hosted_calls, monkeypatch):
    monkeypatch.setattr(session, "request", lambda *_args, **_kwargs: httpx.Response(200, text="<html>"))
    result = CliRunner().invoke(app, ["project", "list"])
    assert result.exit_code == 2
    assert "Unexpected API response" in result.stderr
    assert "CLI compatibility" in result.stderr
