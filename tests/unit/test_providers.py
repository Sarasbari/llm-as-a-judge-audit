"""Unit tests for config loading and async provider adapters (offline via MockTransport)."""

import asyncio
import json
import os
from pathlib import Path

import httpx
import pytest

from judge_audit.config import ConfigurationError, load_app_config, load_dotenv
from judge_audit.providers import (
    GeminiProvider,
    GroqProvider,
    Message,
    MockProvider,
    ProviderError,
    ProviderRequest,
    build_provider,
)


def _sample_request(*, json_mode: bool = True) -> ProviderRequest:
    return ProviderRequest(
        model_id="test-model",
        messages=[
            Message(role="system", content="You are a judge."),
            Message(role="user", content="Evaluate A vs B."),
            Message(role="assistant", content="Prior turn."),
        ],
        temperature=0.0,
        max_tokens=256,
        json_mode=json_mode,
    )


def test_load_app_config_and_mock_provider(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = load_app_config(Path("configs/providers.yaml"), Path("configs/models.yaml"))
    model_cfg, provider_cfg = cfg.get_model("mock_model_a")
    assert model_cfg.provider == "mock"

    provider = build_provider(provider_cfg)
    assert isinstance(provider, MockProvider)

    # Verify configured live roles use Groq + Gemini across three distinct families
    gen_a, _ = cfg.get_role_model("generator_a")
    gen_b, _ = cfg.get_role_model("generator_b")
    judge_c, _ = cfg.get_role_model("judge_c")
    assert gen_a.provider == "groq"
    assert gen_b.provider == "groq"
    assert judge_c.provider == "gemini"
    assert len({gen_a.model_family, gen_b.model_family, judge_c.model_family}) == 3

    # Verify load_dotenv populates missing env vars without overwriting existing ones
    env_file = tmp_path / ".env"
    env_file.write_text('FOO_TEST_KEY="from_dotenv"\nEXISTING_KEY=ignored\n', encoding="utf-8")
    monkeypatch.delenv("FOO_TEST_KEY", raising=False)
    monkeypatch.setenv("EXISTING_KEY", "from_shell")
    load_dotenv(env_file)
    assert os.environ["FOO_TEST_KEY"] == "from_dotenv"
    assert os.environ["EXISTING_KEY"] == "from_shell"

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    _, groq_prov = cfg.get_model("groq_gpt_oss_120b")
    with pytest.raises(ConfigurationError, match="GROQ_API_KEY"):
        build_provider(groq_prov)


def test_groq_provider_normalizes_response_and_headers() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            headers={"x-request-id": "req_groq_123"},
            json={
                "id": "chatcmpl_1",
                "model": "openai/gpt-oss-120b",
                "choices": [
                    {"message": {"content": '{"winner": "A"}'}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 42, "completion_tokens": 7},
            },
        )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            prov = GroqProvider(api_key="test-key", client=client)
            resp = await prov.generate(_sample_request())
            assert resp.text == '{"winner": "A"}'
            assert resp.provider == "groq"
            assert resp.prompt_tokens == 42
            assert resp.completion_tokens == 7
            assert resp.finish_reason == "stop"
            assert resp.request_id == "req_groq_123"

    asyncio.run(run())
    assert captured["auth"] == "Bearer test-key"
    assert captured["body"]["response_format"] == {"type": "json_object"}


def test_groq_provider_retry_classification() -> None:
    def handler_429(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "12"}, text="rate limited")

    def handler_401(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="invalid key")

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler_429)) as c429:
            prov = GroqProvider(api_key="k", client=c429)
            with pytest.raises(ProviderError) as exc_429:
                await prov.generate(_sample_request())
            assert exc_429.value.retryable is True
            assert exc_429.value.status_code == 429
            assert exc_429.value.retry_after_seconds == 12.0

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler_401)) as c401:
            prov = GroqProvider(api_key="k", client=c401)
            with pytest.raises(ProviderError) as exc_401:
                await prov.generate(_sample_request())
            assert exc_401.value.retryable is False
            assert exc_401.value.status_code == 401

    asyncio.run(run())


def test_gemini_provider_maps_roles_and_normalizes_response() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("x-goog-api-key")
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.5-flash",
                "candidates": [
                    {
                        "content": {"parts": [{"text": '{"winner": "TIE"}'}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 9},
            },
        )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            prov = GeminiProvider(api_key="gem-key", client=client)
            resp = await prov.generate(_sample_request())
            assert resp.text == '{"winner": "TIE"}'
            assert resp.provider == "gemini"
            assert resp.prompt_tokens == 50
            assert resp.completion_tokens == 9
            assert resp.finish_reason == "STOP"

    asyncio.run(run())
    assert captured["api_key"] == "gem-key"
    assert captured["body"]["systemInstruction"] == {"parts": [{"text": "You are a judge."}]}
    assert [c["role"] for c in captured["body"]["contents"]] == ["user", "model"]
    assert captured["body"]["generationConfig"]["responseMimeType"] == "application/json"


def test_mock_provider_records_calls() -> None:
    async def run() -> None:
        mock = MockProvider(responder=lambda req: f"ok:{len(req.messages)}")
        resp = await mock.generate(_sample_request())
        assert resp.text == "ok:3"
        assert len(mock.calls) == 1

    asyncio.run(run())

