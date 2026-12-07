"""Common async provider protocol, normalized request/response, and error types."""

from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class Message(BaseModel):
    """Single chat message passed to a provider adapter."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant"]
    content: str


class ProviderRequest(BaseModel):
    """Provider-agnostic generation request."""

    model_config = ConfigDict(extra="forbid")

    model_id: str
    messages: list[Message] = Field(min_length=1)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1024, gt=0)
    json_mode: bool = False
    json_schema: dict[str, Any] | None = None


class NormalizedResponse(BaseModel):
    """Unified provider response returned by all LLM adapters."""

    model_config = ConfigDict(extra="forbid")

    text: str
    provider: str
    model_id: str
    returned_model_version: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: float = Field(ge=0.0)
    request_id: str | None = None
    finish_reason: str | None = None
    raw_response: dict[str, Any] = Field(default_factory=dict)


class ProviderError(Exception):
    """Structured provider failure with retry classification metadata."""

    def __init__(
        self,
        *,
        provider: str,
        message: str,
        status_code: int | None = None,
        retryable: bool = False,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.status_code = status_code
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds


def parse_retry_after(header_value: str | None) -> float | None:
    """Parse numeric Retry-After header seconds when present."""
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
    except ValueError:
        return None
    return max(0.0, seconds)


def is_retryable_status(status_code: int) -> bool:
    """Classify HTTP status codes into transient (retryable) vs permanent."""
    return status_code == 429 or 500 <= status_code < 600


class LLMProvider(Protocol):
    """Async protocol implemented by every provider adapter."""

    provider_name: str

    async def generate(self, request: ProviderRequest) -> NormalizedResponse:
        """Execute a single normalized generation request."""
        ...
