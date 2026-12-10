"""Hosted CLI upload, quote approval and retry semantics with an offline service."""

import hashlib
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pytest

from personascore.general.backend.terminal_submit import _submit

pytestmark = pytest.mark.unit


def test_unattended_submission_uses_a_configured_origin_and_mounted_key(tmp_path, monkeypatch):
    from personascore.general.backend import terminal_submit as cli

    config = tmp_path / "client.toml"
    config.write_text('[client]\npersonascore_origin = "https://team.invalid"\n')
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "PERSONASCORE_API_KEY").write_text("synthetic-project-key")
    monkeypatch.setenv("PSCORE_CONFIG", str(config))
    monkeypatch.setenv("PSCORE_SECRETS_DIR", str(secrets))
    monkeypatch.delenv("PERSONASCORE_API_KEY", raising=False)
    monkeypatch.delenv("PERSONASCORE_ORIGIN", raising=False)
    client = MagicMock()
    monkeypatch.setattr(cli.httpx, "Client", client)
    monkeypatch.setattr(cli, "_submit", lambda *_args, **_kwargs: {"id": "run_1"})

    cli.submit(file=tmp_path / "draft.md", project="study", scorecard_revision=["rubric"])

    options = client.call_args.kwargs
    assert options["base_url"] == "https://team.invalid/api/v1/projects/study/"
    assert options["headers"] == {"Authorization": "Bearer synthetic-project-key"}


@pytest.mark.parametrize(("price", "shortfall", "allowed"), [(2, 0, True), (3, 0, False), (2, 1, False)])
def test_hosted_submit_pins_the_file_and_refuses_over_budget(tmp_path, price, shortfall, allowed):
    from json import loads

    file = tmp_path / "proposal.md"
    file.write_bytes(b"# Pricing")
    calls = []

    def handle(req):
        calls.append(req)
        if req.url.path == "/documents":
            assert loads(req.content)["sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()
            return httpx.Response(200, json={"document_id": "doc_aaaaaaaaaaaaaaaa", "upload_url": None})
        if req.url.path.endswith("/content"):
            assert req.content == file.read_bytes()
            return httpx.Response(204)
        if req.url.path.endswith("/complete"):
            return httpx.Response(200, json={"state": "ready"})
        if req.url.path == "/quotes":
            assert loads(req.content)["pricing_target"]["scoring_input"]["document_id"] == "doc_aaaaaaaaaaaaaaaa"
            return httpx.Response(201, json={"maximum_credits": str(price), "shortfall_credits": str(shortfall), "id": "q"})
        if req.url.path == "/score-runs":
            assert loads(req.content)["scoring_input"]["document_id"] == "doc_aaaaaaaaaaaaaaaa"
            return httpx.Response(201, json={"id": "run_1"})
        return httpx.Response(200, json={"state": "waiting"})

    with httpx.Client(transport=httpx.MockTransport(handle), base_url="https://ps.invalid") as client:
        retry = uuid4()
        if allowed:
            assert _submit(client, file, ["card"], "standard", retry, maximum=Decimal(2))["id"] == "run_1"
            assert calls[-1].headers["Idempotency-Key"] == str(retry)
        else:
            with pytest.raises(ValueError, match="maximum"):
                _submit(client, file, ["card"], "standard", retry, maximum=Decimal(2))
            assert all(req.url.path != "/score-runs" for req in calls)


def test_cloud_cli_finishes_existing_object_after_a_lost_upload_acknowledgment(tmp_path, monkeypatch):
    from personascore.general.backend import terminal_submit as cli

    file = tmp_path / "draft.txt"
    file.write_bytes(b"draft")
    url = "https://storage.example/transfer"
    received = []

    def storage(dest, *, content, headers, timeout):
        assert dest == url and "Authorization" not in headers and content.read() == b"draft"
        return httpx.Response(412, request=httpx.Request("PUT", url))

    monkeypatch.setattr(cli.httpx, "put", storage)

    def handle(req):
        received.append(req.url.path)
        responses = {
            "/documents": {"document_id": "doc_aaaaaaaaaaaaaaaa", "upload_url": url},
            "/documents/doc_aaaaaaaaaaaaaaaa": {"state": "waiting"},
            "/documents/doc_aaaaaaaaaaaaaaaa/complete": {"state": "ready"},
            "/quotes": {"id": "q", "maximum_credits": "1", "shortfall_credits": "0"},
            "/score-runs": {"id": "run_existing"},
        }
        return httpx.Response(200, json=responses[req.url.path])

    with httpx.Client(
        base_url="https://api.example",
        headers={"Authorization": "Bearer project-key"},
        transport=httpx.MockTransport(handle),
    ) as client:
        assert _submit(client, file, ["card"], "standard", uuid4(), maximum=Decimal(1))["id"] == "run_existing"
    assert received.count("/documents/doc_aaaaaaaaaaaaaaaa/complete") == 1


@pytest.fixture
def submission_command(monkeypatch):
    from typer.testing import CliRunner

    from personascore.general.backend import terminal_submit as cli
    from personascore.general.backend.terminal_cli import app

    monkeypatch.setenv("PERSONASCORE_ORIGIN", "https://team.invalid")
    monkeypatch.setenv("PERSONASCORE_API_KEY", "synthetic-project-key")
    submitted = MagicMock(return_value={"id": "run_1"})
    monkeypatch.setattr(cli.httpx, "Client", MagicMock())
    monkeypatch.setattr(cli, "_submit", submitted)

    def invoke(*flags):
        return CliRunner().invoke(
            app, ["score", "submit", "--file", "example.pdf", "--project", "study", "--scorecard-revision", "rubric", *flags]
        )

    return invoke, submitted


def test_score_submit_writes_machine_readable_output_and_requires_overwrite(tmp_path, submission_command):
    import json

    invoke, submitted = submission_command
    output = tmp_path / "run.json"
    output.write_text("keep existing output")
    existing = invoke("--out", str(output))
    assert existing.exit_code == 2
    assert "Output already exists" in existing.stderr
    assert output.read_text() == "keep existing output"
    submitted.assert_not_called()

    replaced = invoke("--out", str(output), "--overwrite")
    assert replaced.exit_code == 0, replaced.output
    assert replaced.stdout == ""
    assert json.loads(output.read_text()) == {"id": "run_1"}
    submitted.assert_called_once()


@pytest.mark.parametrize("maximum", ["nan", "inf", "-inf"])
def test_score_submit_refuses_nonfinite_charge_limits(maximum, submission_command):
    invoke, submitted = submission_command
    result = invoke(f"--max-credits={maximum}")
    assert result.exit_code == 2
    assert "--max-credits" in result.stderr
    assert "finite" in result.stderr
    submitted.assert_not_called()
