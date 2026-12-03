"""Groq Chat Completions async provider adapter."""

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


class GroqProvider:
    """Async adapter for Groq's OpenAI-compatible Chat Completions API."""

    provider_name = "groq"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.groq.com/openai/v1",
        timeout_seconds: float = 60.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._external_client = client

    def build_payload(self, request: ProviderRequest) -> dict[str, Any]:
        """Build Groq Chat Completions JSON request body."""
        payload: dict[str, Any] = {
            "model": request.model_id,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.json_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "judge_output",
                    "strict": True,
                    "schema": request.json_schema,
                },
            }
        elif request.json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    async def generate(self, request: ProviderRequest) -> NormalizedResponse:
        """Send a generation request to Groq and return a NormalizedResponse."""
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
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
        choices = data.get("choices") or []
        if not choices:
            raise ProviderError(
                provider=self.provider_name,
                message="Response contained no choices",
                retryable=False,
            )

        first = choices[0]
        text = first.get("message", {}).get("content") or ""
        usage = data.get("usage") or {}
        request_id = resp.headers.get("x-request-id") or data.get("id")

        return NormalizedResponse(
            text=text,
            provider=self.provider_name,
            model_id=data.get("model", request.model_id),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            latency_ms=latency_ms,
            request_id=request_id,
            finish_reason=first.get("finish_reason"),
            raw_response=data,
        )

