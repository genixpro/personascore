"""Operator configuration commands resolve and validate without contacting services."""

import json

import pytest

from personascore.general.backend.config import REPO_ROOT, Settings
from personascore.general.backend.config_cli import main

pytestmark = pytest.mark.unit


def test_config_show_reports_effective_backend_and_redacts_credentials(monkeypatch, capsys):
    monkeypatch.setenv("DEPLOYMENT_PRESET", "gcp")
    monkeypatch.setenv("MONGODB_URI", "mongodb://name:synthetic-password@db.invalid")
    monkeypatch.setenv("CHECKOUT_RETURN_ORIGIN", "https://name:synthetic-password@app.invalid")
    assert main(["show"]) == 0
    output = capsys.readouterr().out
    assert "records.record_store_backend = mongodb" in output
    assert "records.mongodb_uri = <set> [environment]" in output
    assert "billing.checkout_return_origin = <redacted URL> [environment]" in output
    assert "synthetic-password" not in output


def test_config_init_does_not_overwrite_an_existing_file(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.toml"
    monkeypatch.setenv("PSCORE_CONFIG", str(path))
    assert main(["init"]) == 0
    assert Settings().deployment_preset == "local"
    original = path.read_bytes()
    assert main(["init"]) == 1
    assert path.read_bytes() == original
    assert "config show" in capsys.readouterr().err


def test_missing_config_file_explains_how_to_create_one(tmp_path, monkeypatch, capsys):
    path = tmp_path / "new-installation.toml"
    monkeypatch.setenv("PSCORE_CONFIG", str(path))

    assert main(["validate"]) == 1

    error = capsys.readouterr().err
    assert str(path) in error
    assert "config init" in error


def test_malformed_override_does_not_echo_the_input(monkeypatch, capsys):
    monkeypatch.setenv("PSCORE_OVERRIDES", "synthetic-private-pasted-value")

    assert main(["validate"]) == 1

    error = capsys.readouterr().err
    assert "--set section.key=value" in error
    assert "synthetic-private-pasted-value" not in error


def test_invalid_setting_names_its_toml_key_and_environment_variable(monkeypatch, capsys):
    monkeypatch.setenv("RECORD_STORE_BACKEND", "synthetic-invalid-value")

    assert main(["validate"]) == 1

    error = capsys.readouterr().err
    assert "records.record_store_backend (RECORD_STORE_BACKEND)" in error
    assert "sqlite" in error
    assert "https://errors.pydantic.dev" not in error
    assert "synthetic-invalid-value" not in error


@pytest.mark.parametrize(
    ("backend", "location", "display"),
    [
        ("sqlite", "SQLITE_PATH", "study.sqlite3"),
        ("filesystem", "RECORD_STORE_ROOT", "study-records"),
        ("mongodb", "MONGODB_DB", "personascore_study"),
    ],
)
def test_env_and_launcher_ports_come_from_the_same_settings(tmp_path, monkeypatch, capsys, backend, location, display):
    monkeypatch.setenv("RECORD_STORE_BACKEND", backend)
    monkeypatch.setenv(location, display)
    path = tmp_path / "installation.toml"
    path.write_text("[web]\npscore_api_port = 5610\npscore_web_port = 5611\n")
    monkeypatch.setenv("PSCORE_CONFIG", str(path))
    monkeypatch.delenv("PSCORE_API_PORT", raising=False)
    monkeypatch.delenv("PSCORE_WEB_PORT", raising=False)

    assert main(["env"]) == 0
    values = dict(line.split(maxsplit=1) for line in capsys.readouterr().out.splitlines())
    assert values["RECORD_STORE_BACKEND"] == backend
    assert values[location].endswith(display)

    assert main(["ports"]) == 0
    assert json.loads(capsys.readouterr().out) == [int(values["PSCORE_API_PORT"]), int(values["PSCORE_WEB_PORT"])]


def test_validate_reports_only_requirements_for_the_selected_service(monkeypatch, capsys):
    monkeypatch.setenv("DEPLOYMENT_PRESET", "gcp")
    monkeypatch.setenv("GCP_PROJECT", "")
    monkeypatch.delenv("CAPTURE_ORIGIN", raising=False)
    monkeypatch.delenv("CAPTURE_PRIVATE_ORIGIN", raising=False)
    monkeypatch.setenv("PUBLIC_ORIGIN", "")
    monkeypatch.setenv("CHECKOUT_RETURN_ORIGIN", "http://localhost:5470")
    monkeypatch.setenv("AUTH_MODE", "firebase")

    assert main(["validate", "--role", "api"]) == 1
    api_error = capsys.readouterr().err
    assert "PUBLIC_ORIGIN" in api_error and "Cloud Tasks needs GCP_PROJECT" in api_error
    assert "CAPTURE_ORIGIN" not in api_error

    assert main(["validate", "--role", "worker"]) == 1
    worker_error = capsys.readouterr().err
    assert "CAPTURE_ORIGIN" in worker_error
    assert "PUBLIC_ORIGIN" not in worker_error


def test_config_validate_accepts_an_offline_self_hosted_profile(monkeypatch, capsys):
    monkeypatch.setenv("DEPLOYMENT_PRESET", "self-hosted")
    monkeypatch.setenv("RECORD_STORE_BACKEND", "postgresql")
    monkeypatch.setenv("POSTGRESQL_URL", "postgresql://db.invalid/personascore")
    monkeypatch.setenv("PUBLIC_ORIGIN", "https://team.invalid")
    monkeypatch.setenv("CAPTURE_PRIVATE_ORIGIN", "http://capture:8080")
    monkeypatch.setenv("CAPTURE_SHARED_SECRET", "short")

    assert main(["validate"]) == 1
    assert "CAPTURE_SHARED_SECRET" in capsys.readouterr().err

    monkeypatch.setenv("CAPTURE_SHARED_SECRET", "synthetic-shared-secret-for-a-fixture")
    assert main(["validate"]) == 0
    assert "valid for installation" in capsys.readouterr().out

    monkeypatch.setenv("POSTGRESQL_URL", "invalid")
    assert main(["validate"]) == 1
    assert "POSTGRESQL_URL" in capsys.readouterr().err


def test_validate_and_inspect_a_client_without_loading_app_settings(monkeypatch, capsys):
    monkeypatch.setenv("PERSONASCORE_API_KEY", "synthetic-private-client-key")
    monkeypatch.setenv("PERSONASCORE_ORIGIN", "https://team.invalid")
    monkeypatch.setenv("TASK_QUEUE_BACKEND", "invalid-for-the-app")

    assert main(["show", "--role", "client"]) == 0
    output = capsys.readouterr().out
    assert "client.personascore_api_key = <set> [environment]" in output
    assert "synthetic-private-client-key" not in output
    assert "client.personascore_origin = https://team.invalid [environment]" in output

    assert main(["validate", "--role", "client"]) == 0
    assert "valid for client" in capsys.readouterr().out


def test_reference_matches_the_documented_schema(capsys):
    assert main(["reference"]) == 0
    reference = REPO_ROOT / "docs" / "operations" / "settings-reference.md"
    assert capsys.readouterr().out == reference.read_text()
