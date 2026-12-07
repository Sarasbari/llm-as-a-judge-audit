"""Google Gemini REST API async provider adapter."""

import time
from typing import Any

import httpx

from judge_audit.providers.base import (
    NormalizedResponse,
    ProviderError,
    ProviderRequest,
    is_retryable_status,
    parse_retry_after,
)


class GeminiProvider:
    """Async adapter for Google Gemini's generateContent REST API."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds: float = 60.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._external_client = client

    def build_payload(self, request: ProviderRequest) -> dict[str, Any]:
        """Build Gemini generateContent JSON payload from normalized messages."""
        system_parts = [{"text": m.content} for m in request.messages if m.role == "system"]
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in request.messages
            if m.role != "system"
        ]
        if not contents:
            raise ProviderError(
                provider=self.provider_name,
                message="At least one non-system message is required",
                retryable=False,
            )

        generation_config: dict[str, Any] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_tokens,
        }
        if request.json_schema is not None:
            generation_config["responseMimeType"] = "application/json"
            generation_config["responseSchema"] = request.json_schema
        elif request.json_mode:
            generation_config["responseMimeType"] = "application/json"

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}
        return payload

    async def generate(self, request: ProviderRequest) -> NormalizedResponse:
        """Send a generateContent request to Gemini and return a NormalizedResponse."""
        url = f"{self._base_url}/models/{request.model_id}:generateContent"
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        payload = self.build_payload(request)
        start = time.perf_counter()

        try:
            if self._external_client is not None:
                resp = await self._external_client.post(
                    url, headers=headers, json=payload, timeout=self._timeout
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                provider=self.provider_name,
                message=f"Request timed out: {exc}",
                retryable=True,
            ) from exc
        except httpx.TransportError as exc:
            raise ProviderError(
                provider=self.provider_name,
                message=f"Transport error: {exc}",
                retryable=True,
            ) from exc

        latency_ms = (time.perf_counter() - start) * 1000.0
        if resp.status_code >= 400:
            raise ProviderError(
                provider=self.provider_name,
                status_code=resp.status_code,
                message=f"HTTP {resp.status_code}: {resp.text[:300]}",
                retryable=is_retryable_status(resp.status_code),
                retry_after_seconds=parse_retry_after(resp.headers.get("Retry-After")),
            )

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderError(
                provider=self.provider_name,
                message="Response contained no candidates",
                retryable=False,
            )

        first = candidates[0]
        parts = first.get("content", {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts)
        usage = data.get("usageMetadata") or {}

        return NormalizedResponse(
            text=text,
            provider=self.provider_name,
            model_id=request.model_id,
            returned_model_version=data.get("modelVersion"),
            prompt_tokens=usage.get("promptTokenCount"),
            completion_tokens=usage.get("candidatesTokenCount"),
            latency_ms=latency_ms,
            request_id=resp.headers.get("x-request-id"),
            finish_reason=first.get("finishReason"),
            raw_response=data,
        )
