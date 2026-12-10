# pyright: strict
"""Settings for the unattended CLI client."""

from typing import ClassVar
from urllib.parse import urlsplit

from pydantic import BaseModel, Field
from pydantic_settings import SettingsConfigDict

from personascore.general.backend.config_sources import InstallationSettings


class SubmitOptions(BaseModel):
    """The unattended CLI settings declared in the private `[client]` section."""

    personascore_origin: str = Field(default="https://app.personascore.app", description="Origin for unattended scoring.")
    personascore_api_key: str = Field(default="", repr=False, description="Project API key for unattended scoring.")


class SubmitSettings(InstallationSettings, SubmitOptions):  # pyright: ignore[reportIncompatibleVariableOverride]
    """Resolve the client separately from the installation that runs the app."""

    model_config = SettingsConfigDict(env_file=None)
    sections: ClassVar[dict[str, type[BaseModel]]] = {"client": SubmitOptions}

    def submission_origin(self) -> str:
        """Check the configured destination before putting a project key on a request."""
        if not self.personascore_api_key:
            raise ValueError("Set PERSONASCORE_API_KEY for unattended scoring.")
        origin = self.personascore_origin.rstrip("/")
        try:
            parts = urlsplit(origin)
        except ValueError:
            raise ValueError("Set PERSONASCORE_ORIGIN to an HTTPS origin or HTTP loopback.") from None
        loopback = parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            not parts.hostname
            or parts.username is not None
            or parts.query
            or parts.fragment
            or not (parts.scheme == "https" or loopback)
        ):
            raise ValueError("Set PERSONASCORE_ORIGIN to an HTTPS origin or HTTP loopback.")
        return origin
