# pyright: strict
"""Gemini on Vertex AI through Pydantic AI: building the model, and the one schema change Gemini needs.

The agents' output schemas are written for Claude. Gemini accepts them with one exception: it rejects an enum with
very many values (the ontology's 159 document types fail; its 24 attributes pass). `LooseEnumTransformer` sends such
an enum to Gemini as a plain string whose description lists the allowed values. The reply is still validated against
the real enum by Pydantic, and an invalid value gets Pydantic AI's output retry with the validation error, so the
answers the code sees are the same either way. Claude is untouched: this transformer is used only for Gemini.

`pydantic-ai-slim[google]` would pin google-genai below 3, which the embeddings already use, so the extra is not
declared; Pydantic AI's Google model is used with the google-genai the app depends on (pyproject.toml), and the live
checks and evals cover that pairing.
"""

from __future__ import annotations

from pydantic_ai.models.google import GoogleModel
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.profiles.google import GoogleJsonSchemaTransformer, google_cloud_model_profile, merge_profile
from pydantic_ai.providers.google_cloud import GoogleCloudProvider

from personascore.general.backend.config import Settings

# Enums longer than this go to Gemini as a described string. Gemini accepted synthetic enums of 150 short values but
# rejected the 159 document types, so the limit sits around there; 100 keeps a margin and leaves every smaller enum
# (attributes, entity types, value types) constrained as it is for Claude.
MAX_ENUM_VALUES = 100


def is_gemini(model_name: str) -> bool:
    """Whether a model id names a Gemini model (the rest are Claude)."""
    return model_name.startswith("gemini")


class LooseEnumTransformer(GoogleJsonSchemaTransformer):
    """Gemini's schema transformer, plus: an enum over MAX_ENUM_VALUES becomes a string listing its values."""

    def transform(self, schema: dict[str, object]) -> dict[str, object]:
        """Transform one schema node as Pydantic AI does for Gemini, then loosen an oversized enum."""
        schema = super().transform(schema)
        values = schema.get("enum")
        if isinstance(values, list) and len(values) > MAX_ENUM_VALUES:  # pyright: ignore[reportUnknownArgumentType]
            del schema["enum"]
            listed = ", ".join(str(v) for v in values)  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            note = f"Exactly one of: {listed}."
            existing = schema.get("description")
            schema["description"] = f"{existing} {note}" if isinstance(existing, str) and existing else note
            schema["type"] = "string"
        return schema


def profile(model_name: str) -> ModelProfile:
    """Pydantic AI's profile for this Gemini model on Vertex, with the enum-loosening transformer."""
    return merge_profile(google_cloud_model_profile(model_name), {"json_schema_transformer": LooseEnumTransformer})


def google_cloud_provider(settings: Settings, location: str) -> GoogleCloudProvider:
    """Authenticate a worker or local developer to Vertex AI."""
    credentials = None
    # Local development without application default credentials (Settings.vertex_access_token); in the cloud the
    # provider falls back to ADC, the runtime service account.
    if settings.vertex_access_token:
        from google.oauth2.credentials import Credentials  # noqa: PLC0415  # only when a token is configured

        credentials = Credentials(settings.vertex_access_token)  # pyright: ignore[reportUnknownVariableType]
    return GoogleCloudProvider(project=settings.vertex_project(), location=location, credentials=credentials)  # pyright: ignore[reportUnknownArgumentType]


def gemini_model(model_name: str, settings: Settings) -> GoogleModel:
    """A Gemini model on Vertex AI in the app's project."""
    provider = google_cloud_provider(settings, settings.gemini_location)
    return GoogleModel(model_name, provider=provider, profile=profile(model_name))
