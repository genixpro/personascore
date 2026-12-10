"""Settings refuse values the app cannot use, so a misconfigured deployment fails at start-up, not mid-pass."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from personascore.general.backend.config import Settings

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
    with pytest.raises(ValueError, match="MCP_ORIGIN"):
        _ = Settings.model_validate({"env": "cloud"}).agent_origin


def test_cloud_discovery_accepts_the_configured_checkout_origin():
    """Existing hosted installations already supply a canonical HTTPS checkout origin."""
    settings = Settings.model_validate({"env": "cloud", "billing_origin": "https://selfhost.example"})
    assert settings.agent_origin == "https://selfhost.example"


@pytest.mark.parametrize(
    ("fields", "backend"),
    [
        ({}, "filesystem"),
        ({"mongodb_db": "existing"}, "mongodb"),
        ({"env": "cloud"}, "mongodb"),
        ({"mongodb_db": "existing", "data_backend": "sqlite"}, "sqlite"),
    ],
)
def test_data_backend_selection(fields, backend):
    assert Settings.model_validate(fields).selected_data_backend == backend


def test_fresh_laptop_selects_direct_models_from_its_only_key():
    settings = Settings.model_validate({"deployment_preset": "local", "anthropic_api_key": "offline"})
    assert settings.model_analysis == "anthropic:claude-haiku-5-5"
    assert settings.model_extract == settings.model_analysis


def test_explicit_grader_does_not_change_the_extraction_model():
    settings = Settings.model_validate(
        {"deployment_preset": "self-hosted", "gemini_api_key": "offline", "model_grade": "compatible:local-judge"}
    )
    assert settings.standard_model == "compatible:local-judge"
    assert settings.model_analysis.startswith("gemini:")


def test_explicit_gcp_preset_configures_the_hosted_runtime():
    settings = Settings.model_validate({"deployment_preset": "gcp", "auth_dev_user": "old-local-user"})
    assert (settings.selected_auth_mode, settings.work_backend, settings.files_backend) == ("firebase", "cloud_tasks", "gcs")
    assert settings.billing_mode == "prepaid"
