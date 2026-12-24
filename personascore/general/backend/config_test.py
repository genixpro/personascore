"""Settings refuse values the app cannot use, so a misconfigured deployment fails at start-up, not mid-pass."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from pydantic_settings import SettingsError

from personascore.general.backend.config import Settings
from personascore.general.backend.config_sources import inspect_settings

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("field", ["effort_extract", "effort_analysis"])
def test_an_effort_level_claude_does_not_know_is_refused(field: str):
    """Effort goes straight into every request; an unknown level would fail each call instead of the start-up."""
    with pytest.raises(ValidationError, match=field):
        Settings.model_validate({field: "extreme"})


@pytest.mark.parametrize("level", ["low", "medium", "high", "xhigh", "max"])
def test_every_effort_level_claude_knows_is_accepted(level: str):
    """The levels are Claude's own (Pydantic AI's AnthropicEffort), so none of them is refused."""
    settings = Settings.model_validate({"effort_extract": level, "effort_analysis": level})
    assert (settings.effort_extract, settings.effort_analysis) == (level, level), f"expected {level} to be kept"


def test_every_agent_defaults_to_gemini_flash_while_the_pipeline_is_being_wired():
    """Gemini 3.8 Flash is the default for every model call: cheap enough for end-to-end testing.

    A deliberate, temporary choice carried over from the platform this was ported from. The design's phase 0
    spikes (docs/design/v1.md) measure the candidates and settle the real defaults. Change this test with them.
    """
    settings = Settings.model_validate({})
    assert (settings.model_extract, settings.model_analysis) == ("gemini-3.8-flash", "gemini-3.8-flash")


def test_an_unconfigured_install_cannot_make_a_paid_request():
    """Local commands can start without a cloud account, while Vertex needs an explicit project."""
    settings = Settings.model_validate({})
    assert settings.gcp_project == ""
    with pytest.raises(ValueError, match="GCP_PROJECT"):
        settings.vertex_project()


def test_cloud_discovery_requires_an_operator_owned_origin():
    """A self-hosted instance must never direct an OAuth client back to the official service."""
    with pytest.raises(ValueError, match="PUBLIC_ORIGIN"):
        _ = Settings.model_validate({"runtime_environment": "cloud"}).resolved_public_origin


def test_checkout_uses_the_public_origin_unless_overridden():
    settings = Settings(runtime_environment="cloud", public_origin="https://app.example")
    assert settings.resolved_checkout_return_origin == "https://app.example"
    settings.checkout_return_origin = "https://shop.example/"
    assert settings.resolved_checkout_return_origin == "https://shop.example"
    assert settings.resolved_public_origin == "https://app.example"


@pytest.mark.parametrize(
    ("fields", "backend"),
    [
        ({}, "filesystem"),
        ({"mongodb_db": "existing"}, "mongodb"),
        ({"runtime_environment": "cloud"}, "mongodb"),
        ({"mongodb_db": "existing", "record_store_backend": "sqlite"}, "sqlite"),
    ],
)
def test_data_backend_selection(fields, backend):
    assert Settings.model_validate(fields).selected_record_store_backend == backend


def test_fresh_laptop_selects_direct_models_from_its_only_key():
    settings = Settings.model_validate({"deployment_preset": "local", "anthropic_api_key": "offline"})
    assert settings.model_analysis == "anthropic:claude-haiku-5-5"
    assert settings.model_extract == settings.model_analysis
    assert settings.research_model == settings.model_analysis


def test_explicit_grader_does_not_change_the_extraction_model():
    settings = Settings.model_validate(
        {"deployment_preset": "self-hosted", "gemini_api_key": "offline", "standard_judge_model": "compatible:local-judge"}
    )
    assert settings.standard_model == "compatible:local-judge"
    assert settings.model_analysis.startswith("gemini:")


def test_explicit_gcp_preset_configures_the_hosted_runtime():
    settings = Settings.model_validate({"deployment_preset": "gcp", "auth_dev_user": "old-local-user"})
    assert (settings.selected_auth_mode, settings.task_queue_backend, settings.artifact_store_backend) == (
        "firebase",
        "cloud_tasks",
        "gcs",
    )
    assert settings.billing_mode == "prepaid"


def test_a_sectioned_file_yields_to_environment_and_explicit_overrides(tmp_path, monkeypatch):
    path = tmp_path / "instance.toml"
    path.write_text('[records]\nrecord_store_backend = "sqlite"\n[deployment]\ndeployment_preset = "local"\n')
    monkeypatch.setenv("PSCORE_CONFIG", str(path))
    from_file = Settings()
    assert (from_file.selected_record_store_backend, from_file.billing_mode) == ("sqlite", "unmetered")
    monkeypatch.setenv("RECORD_STORE_BACKEND", "filesystem")
    assert Settings().selected_record_store_backend == "filesystem"
    assert Settings(record_store_backend="mongodb").selected_record_store_backend == "mongodb"


@pytest.mark.parametrize(("key", "value"), [("artifact_store_backend", "gcss"), ("task_queue_backend", "databse")])
def test_misspelled_backend_cannot_fall_back_to_local(key, value):
    with pytest.raises(ValidationError, match=key):
        Settings.model_validate({key: value})


def test_all_sources_use_one_precedence_order(tmp_path, monkeypatch):
    dotenv = tmp_path / ".env"
    dotenv.write_text("export PSCORE_WEB_PORT=5610 # legacy\nOPENAI_API_KEY=\n")
    mounted = tmp_path / "secrets"
    mounted.mkdir()
    (mounted / "OPENAI_API_KEY").write_text("synthetic-mounted-key")
    config = tmp_path / "installation.toml"
    config.write_text("[web]\npscore_web_port = 5611\n")
    monkeypatch.setitem(Settings.model_config, "env_file", dotenv)
    monkeypatch.setenv("PSCORE_SECRETS_DIR", str(mounted))
    monkeypatch.setenv("PSCORE_CONFIG", str(config))
    monkeypatch.setenv("PSCORE_WEB_PORT", "5612")
    monkeypatch.setenv("PSCORE_OVERRIDES", "web.pscore_web_port=5613")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    settings, sources = inspect_settings(Settings)
    assert settings.pscore_web_port == 5613 and sources["pscore_web_port"] == "CLI override"
    assert settings.openai_api_key == "" and sources["openai_api_key"] == ".env"
    monkeypatch.delenv("PSCORE_OVERRIDES")
    assert Settings().pscore_web_port == 5612
    monkeypatch.delenv("PSCORE_WEB_PORT")
    assert Settings().pscore_web_port == 5611
    config.write_text("")
    assert Settings().pscore_web_port == 5610
    dotenv.write_text("")
    settings, sources = inspect_settings(Settings)
    assert settings.openai_api_key == "synthetic-mounted-key" and sources["openai_api_key"] == "mounted secret"


def test_config_rejects_a_misspelled_toml_key(tmp_path, monkeypatch):
    config = tmp_path / "installation.toml"
    config.write_text('[records]\ndata_backed = "sqlite"\n')
    monkeypatch.setenv("PSCORE_CONFIG", str(config))
    with pytest.raises(SettingsError, match=r"records\.data_backed"):
        Settings()


def test_clean_install_resolves_record_artifact_and_queue_settings(tmp_path, monkeypatch):
    config = tmp_path / "installation.toml"
    config.write_text(
        '[records]\nrecord_store_backend = "sqlite"\n'
        '[artifacts]\nartifact_store_backend = "local"\n'
        '[work]\ntask_queue_backend = "record_store"\n'
        '[auth]\nauth_mode = "password"\n'
        '[web]\npublic_origin = "https://install.example"\n'
    )
    monkeypatch.setenv("PSCORE_CONFIG", str(config))
    monkeypatch.setenv("RECORD_STORE_BACKEND", "filesystem")
    settings, sources = inspect_settings(Settings)
    assert settings.selected_record_store_backend == "filesystem"
    assert sources["record_store_backend"] == "environment"
    assert settings.artifact_store_backend == "local"
    assert settings.task_queue_backend == "record_store"
    assert settings.selected_auth_mode == "password"
    assert settings.resolved_public_origin == "https://install.example"
