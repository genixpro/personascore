# pyright: strict
"""Construct an operator-selected model without initializing another provider's credentials."""

from contextlib import AsyncExitStack

from anthropic import AsyncAnthropic
from openai import AsyncOpenAI
from pydantic_ai.embeddings.base import EmbeddingModel
from pydantic_ai.embeddings.google import GoogleEmbeddingModel
from pydantic_ai.embeddings.openai import OpenAIEmbeddingModel
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIResponsesModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.openai import OpenAIProvider

from personascore.general.backend.config import Settings


def _required(value: str, setting: str) -> str:
    if not value.strip():
        raise ValueError(f"Configure {setting} for this model provider.")
    return value


def direct_model(route: str, settings: Settings, clients: AsyncExitStack) -> Model:
    """Resolve a qualified model name. Keep endpoint credentials separate from public vendor keys."""
    provider, _, model = route.partition(":")
    _required(model, "a model name after the provider prefix")
    if provider == "gemini":
        google = GoogleProvider(api_key=_required(settings.gemini_api_key, "GEMINI_API_KEY"))
        clients.push_async_callback(google.client.aio.aclose)
        return GoogleModel(model, provider=google)
    # The registry owns each asynchronous SDK client for the lifetime of the grading run.
    if provider == "anthropic":
        anthropic = AsyncAnthropic(api_key=_required(settings.anthropic_api_key, "ANTHROPIC_API_KEY"), max_retries=0)
        clients.push_async_callback(anthropic.close)
        return AnthropicModel(model, provider=AnthropicProvider(anthropic_client=anthropic))
    adapter = _openai_provider(provider, settings, clients)
    if provider == "compatible":
        return OpenAIChatModel(model, provider=adapter)
    return OpenAIResponsesModel(model, provider=adapter)


def _openai_provider(provider: str, settings: Settings, clients: AsyncExitStack) -> OpenAIProvider:
    """Keep local endpoints and vendor keys in separate clients."""
    if provider == "compatible":
        url = _required(settings.compatible_base_url, "COMPATIBLE_BASE_URL")
        key = settings.compatible_api_key or "local"
    elif provider == "openai":
        url = "https://api.openai.com/v1"
        key = _required(settings.openai_api_key, "OPENAI_API_KEY")
    else:
        raise ValueError(f"Unknown model provider {provider!r}.")
    client = AsyncOpenAI(base_url=url, api_key=key, max_retries=0)
    clients.push_async_callback(client.close)
    return OpenAIProvider(openai_client=client)


def direct_embedding(route: str, settings: Settings, clients: AsyncExitStack) -> EmbeddingModel:
    """Embeddings can use a separate vendor from the judge."""
    provider, _, model = route.partition(":")
    _required(model, "MODEL_EMBEDDING")
    if provider == "gemini":
        google = GoogleProvider(api_key=_required(settings.gemini_api_key, "GEMINI_API_KEY"))
        clients.push_async_callback(google.client.aio.aclose)
        return GoogleEmbeddingModel(model, provider=google)
    return OpenAIEmbeddingModel(model, provider=_openai_provider(provider, settings, clients))
