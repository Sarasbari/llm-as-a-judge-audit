"""Deterministic offline MockProvider for tests and CI."""

from collections.abc import Callable

from judge_audit.providers.base import NormalizedResponse, ProviderRequest


class MockProvider:
    """Offline deterministic provider returning scripted or computed responses."""

    provider_name = "mock"

    def __init__(
        self,
        responder: Callable[[ProviderRequest], str] | None = None,
    ) -> None:
        self._responder = responder
        self.calls: list[ProviderRequest] = []

    async def generate(self, request: ProviderRequest) -> NormalizedResponse:
        """Return a deterministic NormalizedResponse without network calls."""
        self.calls.append(request)
        text = (
            self._responder(request)
            if self._responder is not None
            else f"mock-response:{request.model_id}"
        )
        return NormalizedResponse(
            text=text,
            provider=self.provider_name,
            model_id=request.model_id,
            returned_model_version=request.model_id,
            prompt_tokens=10,
            completion_tokens=10,
            latency_ms=1.0,
            request_id=f"mock-{len(self.calls)}",
            finish_reason="stop",
            raw_response={"mock": True, "call_index": len(self.calls)},
        )
