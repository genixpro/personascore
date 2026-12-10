# pyright: strict
"""Load installation settings in one order and record source names for inspection."""

import os
import tomllib
from contextvars import ContextVar
from pathlib import Path
from typing import ClassVar, cast

from pydantic import BaseModel
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict, SettingsError
from pydantic_settings.sources import InitSettingsSource, SecretsSettingsSource

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_FILE = "personascore.toml"
_trace: ContextVar[dict[str, str] | None] = ContextVar("setting_sources", default=None)


class TomlSource(InitSettingsSource):
    """A sectioned TOML file flattened to the shared field names."""


class InvocationSource(InitSettingsSource):
    """Explicit `pscore` overrides passed to its child process."""


def config_path(*, default: bool = True) -> Path | None:
    """The explicitly selected file, or the installation's file when present."""
    if selected := os.environ.get("PSCORE_CONFIG"):
        return Path(selected).expanduser()
    path = REPO_ROOT / CONFIG_FILE
    return path if default and path.is_file() else None


class SourceTrace(InitSettingsSource):
    """Collect the winning source for each setting without retaining its input."""

    def __call__(self) -> dict[str, object]:
        """Record sources in descending priority."""
        trace = _trace.get()
        if trace is not None:
            labels = {
                "InitSettingsSource": "invocation",
                "InvocationSource": "CLI override",
                "EnvSettingsSource": "environment",
                "TomlSource": "TOML",
                "DotEnvSettingsSource": ".env",
                "SecretsSettingsSource": "mounted secret",
            }
            for name, values in self.settings_sources_data.items():
                for field in values:
                    trace.setdefault(field, labels.get(name, name))
        return {}


class InstallationSettings(BaseSettings):
    """Source and precedence rules shared by typed installation schemas."""

    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore", hide_input_in_errors=True)
    sections: ClassVar[dict[str, type[BaseModel]]] = {}

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Explicit overrides win, with legacy dotenv and secret precedence preserved."""
        if directory := os.environ.get("PSCORE_SECRETS_DIR"):
            file_secret_settings = SecretsSettingsSource(settings_cls, secrets_dir=directory)
        return (
            init_settings,
            InvocationSource(settings_cls, cls.invocation_settings()),
            env_settings,
            TomlSource(settings_cls, cls.toml_settings()),
            dotenv_settings,
            file_secret_settings,
            SourceTrace(settings_cls, {}),
        )

    @classmethod
    def toml_settings(cls) -> dict[str, object]:
        """Validate the names in a sectioned installation file and flatten known fields."""
        path = config_path(default=cls.model_config.get("env_file") is not None)
        if path is None:
            return {}
        try:
            with path.open("rb") as stream:
                sections: dict[str, object] = tomllib.load(stream)
        except FileNotFoundError as error:
            raise SettingsError(
                f"Configuration file {path} does not exist. Choose an existing file or run config init."
            ) from error
        except OSError as error:
            raise SettingsError(f"Cannot read configuration file {path}.") from error
        except (ValueError, UnicodeError) as error:
            raise SettingsError(f"Invalid TOML in configuration file {path}.") from error
        # Validate the owned sections even when an environment variable overrides one of their values.
        values: dict[str, object] = {}
        for section, options in sections.items():
            if not isinstance(options, dict) or (model := cls.sections.get(section)) is None:
                raise SettingsError(f"Unknown or invalid configuration section [{section}] in {path}.")
            options_by_name = cast("dict[str, object]", options)
            for key, value in options_by_name.items():
                if key not in model.model_fields:
                    raise SettingsError(f"Unknown setting {section}.{key} in {path}.")
                values[key] = value
        return values

    @classmethod
    def invocation_settings(cls) -> dict[str, object]:
        """Decode TOML assignments passed to the process by the CLI."""
        values: dict[str, object] = {}
        for override in os.environ.get("PSCORE_OVERRIDES", "").splitlines():
            name, separator, value = override.partition("=")
            # Without a separator, the entire argument may be an accidentally pasted credential.
            if not separator:
                raise SettingsError("Use --set section.key=value for each override.")
            section, _, key = name.partition(".")
            model = cls.sections.get(section)
            if model is None or key not in model.model_fields:
                raise SettingsError(f"Unknown override {name!r}. Run pscore config reference for setting names.")
            if not model.model_fields[key].repr:
                raise SettingsError(f"Supply {name} through the environment or a mounted secret.")
            # TOML gives inline lists and booleans their types. Bare identifiers are convenient in a shell.
            try:
                values[key] = tomllib.loads(f"value = {value}")["value"]
            except tomllib.TOMLDecodeError:
                values[key] = value
        return values


def inspect_settings[S: InstallationSettings](model: type[S]) -> tuple[S, dict[str, str]]:
    """Resolve settings once while collecting winning sources."""
    sources: dict[str, str] = {}
    token = _trace.set(sources)
    try:
        settings = model()
    finally:
        _trace.reset(token)
    return settings, sources
