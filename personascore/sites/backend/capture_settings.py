# pyright: strict
"""Configuration owned by the isolated page capture process."""

from typing import ClassVar, Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_settings import SettingsConfigDict

from personascore.general.backend.config_sources import InstallationSettings
from personascore.general.backend.work_settings import CaptureCredentials


class CaptureServiceOptions(CaptureCredentials):
    """Settings declared in the private `[capture_service]` section."""

    capture_auth_mode: Literal["cloud-run", "shared-secret"] = Field(
        default="cloud-run", description="Use platform IAM or a worker-only shared secret."
    )


class CaptureServiceSettings(  # pyright: ignore[reportIncompatibleVariableOverride]  # Settings and schema config types.
    InstallationSettings, CaptureServiceOptions
):
    """The capture service reads only its own settings and an explicitly selected file."""

    model_config = SettingsConfigDict(env_file=None)
    sections: ClassVar[dict[str, type[BaseModel]]] = {"capture_service": CaptureServiceOptions}

    @model_validator(mode="after")
    def check_authentication(self) -> "CaptureServiceSettings":
        """Fail if shared-secret authentication has no usable secret."""
        if self.capture_auth_mode == "shared-secret" and len(self.capture_shared_secret) < 32:
            raise ValueError("Configure CAPTURE_SHARED_SECRET with at least 32 characters.")
        return self
