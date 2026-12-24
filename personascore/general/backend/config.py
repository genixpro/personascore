# pyright: strict
"""Compose the installation schema and derive effective deployment settings."""

from functools import lru_cache
from typing import ClassVar, Literal

from pydantic import BaseModel

from personascore.general.backend.billing.settings import BillingSettings
from personascore.general.backend.config_sources import REPO_ROOT, InstallationSettings
from personascore.general.backend.events.settings import EventSettings
from personascore.general.backend.llm.settings import ModelEffort, ModelSettings
from personascore.general.backend.runtime_settings import LimitSettings, PlatformSettings, WebSettings
from personascore.general.backend.storage_settings import ArtifactSettings, RecordSettings, RecordStoreBackend
from personascore.general.backend.tenancy.settings import AuthSettings
from personascore.general.backend.work_settings import CaptureSettings, WorkSettings

__all__ = [
    "REPO_ROOT",
    "SAMPLES_PER_MODEL",
    "STANDARD_MODELS",
    "STANDARD_PANEL",
    "STANDARD_SAMPLES",
    "ModelEffort",
    "RecordStoreBackend",
    "Settings",
    "get_settings",
]

# This identifier pins the model set, sample order and billing contract on each quote and run.
STANDARD_MODELS = ("gpt-6-luna", "claude-haiku-5-5", "gemini-3.1-flash-lite")
SAMPLES_PER_MODEL = 3
STANDARD_SAMPLES = len(STANDARD_MODELS) * SAMPLES_PER_MODEL
STANDARD_PANEL = " + ".join(STANDARD_MODELS) + " (3 each)"


class Settings(  # pyright: ignore[reportIncompatibleVariableOverride]  # BaseSettings adds keys to BaseModel.model_config.
    InstallationSettings,
    PlatformSettings,
    AuthSettings,
    ModelSettings,
    RecordSettings,
    ArtifactSettings,
    WorkSettings,
    CaptureSettings,
    BillingSettings,
    EventSettings,
    WebSettings,
    LimitSettings,
):
    """Settings shared by the API, worker and local product CLI."""

    sections: ClassVar[dict[str, type[BaseModel]]] = {
        "deployment": PlatformSettings,
        "auth": AuthSettings,
        "models": ModelSettings,
        "records": RecordSettings,
        "artifacts": ArtifactSettings,
        "work": WorkSettings,
        "capture": CaptureSettings,
        "billing": BillingSettings,
        "events": EventSettings,
        "web": WebSettings,
        "limits": LimitSettings,
    }

    @property
    def selected_auth_mode(self) -> str:
        """Existing installations retain their Firebase or local development identity."""
        if self.auth_mode:
            return self.auth_mode
        if self.deployment_preset == "self-hosted":
            return "password"
        if self.deployment_preset == "local" or (
            self.deployment_preset is None and self.runtime_environment == "local" and self.auth_dev_user
        ):
            return "shared_identity"
        return "firebase"

    @property
    def shared_email(self) -> str | None:
        """Identity used only when interactive sign-in is disabled."""
        return (self.auth_dev_user or "dev@example.com") if self.selected_auth_mode == "shared_identity" else None

    @property
    def human_authority(self) -> str:
        """Namespace sessions by their verifying identity authority."""
        return f"oidc:{self.oidc_issuer}:{self.oidc_client_id}" if self.selected_auth_mode == "oidc" else "local"

    def model_post_init(self, context: object) -> None:
        """Choose defaults once. Explicit task settings and historical model names retain their meaning."""
        super().model_post_init(context)
        if self.deployment_preset in ("gcp", "self-hosted"):
            if "runtime_environment" not in self.model_fields_set:
                self.runtime_environment = "cloud"
            if "task_queue_backend" not in self.model_fields_set:
                self.task_queue_backend = "cloud_tasks" if self.deployment_preset == "gcp" else "record_store"
        # Keep explicit storage settings when an operator selects a deployment preset.
        if self.deployment_preset == "gcp" and "artifact_store_backend" not in self.model_fields_set:
            self.artifact_store_backend = "gcs"
        if self.deployment_preset not in ("local", "self-hosted"):
            return
        self._self_hosted_models()

    def _self_hosted_models(self) -> None:
        """Select local model and credit defaults from the operator's explicit settings."""
        if "billing_mode" not in self.model_fields_set:
            self.billing_mode = "unmetered"
        # A single configured key can run both extraction and analysis without Vertex credentials.
        if "model_analysis" not in self.model_fields_set:
            if self.openai_api_key:
                self.model_analysis = "openai:gpt-6-luna"
            elif self.anthropic_api_key:
                self.model_analysis = "anthropic:claude-haiku-5-5"
            elif self.gemini_api_key:
                self.model_analysis = "gemini:gemini-3.8-flash"
            else:
                self.model_analysis = "openai:gpt-6-luna"
        # Embeddings and artwork can have their own credentials even with a single text judge.
        if "model_embedding" not in self.model_fields_set:
            if self.openai_api_key:
                self.model_embedding = "openai:text-embedding-3-small"
            elif self.gemini_api_key:
                self.model_embedding = "gemini:gemini-embedding-001"
        if "image_generation_model" not in self.model_fields_set:
            self.image_generation_model = "gemini:gemini-3.1-flash-image"
        if "model_extract" not in self.model_fields_set:
            self.model_extract = self.model_analysis

    @property
    def research_model(self) -> str:
        """The model used to research a persona."""
        return self.model_research or self.model_analysis

    @property
    def standard_model(self) -> str:
        """The model or fixed panel a new Standard score will run."""
        if self.standard_judge_model:
            return self.standard_judge_model
        return self.model_analysis if self.deployment_preset in ("local", "self-hosted") else STANDARD_PANEL

    @property
    def checkout_mode(self) -> Literal["disabled", "test", "live"]:
        """Enable payments only when both credentials and the configured return origin match the mode."""
        if not self.stripe_secret_key.startswith((f"sk_{self.stripe_mode}_", f"rk_{self.stripe_mode}_")):
            return "disabled"
        if not self.stripe_webhook_secret.startswith("whsec_"):
            return "disabled"
        if self.stripe_mode == "live":
            try:
                if not self.resolved_checkout_return_origin.startswith("https://"):
                    return "disabled"
            except ValueError:
                return "disabled"
        return self.stripe_mode

    @property
    def resolved_checkout_return_origin(self) -> str:
        """Use the default public origin unless Checkout has its own return host."""
        return (self.checkout_return_origin or self.resolved_public_origin).rstrip("/")

    @property
    def resolved_public_origin(self) -> str:
        """Use a configured canonical origin for OAuth even behind a proxy with a different Host."""
        if self.public_origin:
            return self.public_origin.rstrip("/")
        if self.runtime_environment == "cloud":
            raise ValueError("Set PUBLIC_ORIGIN to the HTTPS origin of this deployment.")
        return f"http://localhost:{self.pscore_web_port}"

    def vertex_project(self) -> str:
        """Require the operator to choose a billing project before a live provider can load credentials."""
        if not self.gcp_project.strip():
            raise ValueError("Set GCP_PROJECT to your own Vertex AI project before starting a paid job.")
        return self.gcp_project

    @property
    def selected_record_store_backend(self) -> RecordStoreBackend:
        """Keep explicitly configured MongoDB installations and hosted defaults on MongoDB."""
        if self.record_store_backend:
            return self.record_store_backend
        if self.runtime_environment != "local" or {"mongodb_uri", "mongodb_db"} & self.model_fields_set:
            return "mongodb"
        return "filesystem"


@lru_cache
def get_settings() -> Settings:
    """The settings for this process, read once.

    Cached, so the environment and `.env` are read on the first call only and later changes to them are not seen.
    Route tests swap settings with `app.dependency_overrides[get_settings]` (FastAPI routes take it as a dependency)
    rather than by editing the environment, which the cached instance would not see.
    """
    return Settings()
