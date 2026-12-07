"""Provider factory and exports."""

import httpx

from judge_audit.config import ConfigurationError, ProviderConfig, resolve_api_key
from judge_audit.providers.base import (
    LLMProvider,
    Message,
    NormalizedResponse,
    ProviderError,
    ProviderRequest,
)
from judge_audit.providers.gemini import GeminiProvider
from judge_audit.providers.groq import GroqProvider
from judge_audit.providers.mock import MockProvider
from judge_audit.providers.schema_adapter import provider_schema

__all__ = [
    "GeminiProvider",
    "GroqProvider",
    "LLMProvider",
    "Message",
    "MockProvider",
    "NormalizedResponse",
    "ProviderError",
    "ProviderRequest",
    "build_provider",
    "provider_schema",
]


def build_provider(
    provider_cfg: ProviderConfig,
    *,
    client: httpx.AsyncClient | None = None,
) -> LLMProvider:
    """Instantiate a provider adapter from validated ProviderConfig."""
    if provider_cfg.type == "mock":
        return MockProvider()

    api_key = resolve_api_key(provider_cfg)
    assert api_key is not None

    if provider_cfg.type == "groq":
        return GroqProvider(
            api_key=api_key,
            base_url=provider_cfg.base_url,
            timeout_seconds=provider_cfg.timeout_seconds,
            client=client,
        )
    if provider_cfg.type == "gemini":
        return GeminiProvider(
            api_key=api_key,
            base_url=provider_cfg.base_url,
            timeout_seconds=provider_cfg.timeout_seconds,
            client=client,
        )
    raise ConfigurationError(f"Unsupported provider type: '{provider_cfg.type}'")
