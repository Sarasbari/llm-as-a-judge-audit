"""Unit tests for config loading and async provider adapters (offline via MockTransport)."""

import asyncio
import json
import os
from pathlib import Path

import httpx
import pytest

from judge_audit.config import ConfigurationError, ModelConfig, load_app_config, load_dotenv
from judge_audit.evaluation.judge import JudgeOutputSchema
from judge_audit.infrastructure.cache import ResponseCache
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers import (
    GeminiProvider,
    GroqProvider,
    Message,
    MockProvider,
    ProviderError,
    ProviderRequest,
    build_provider,
    provider_schema,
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


def test_load_app_config_and_mock_provider(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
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
                "choices": [{"message": {"content": '{"winner": "A"}'}, "finish_reason": "stop"}],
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

    def handler_429_body(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="Rate limit reached. Please try again in 4.5375s.")

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler_429)) as c429:
            prov = GroqProvider(api_key="k", client=c429)
            with pytest.raises(ProviderError) as exc_429:
                await prov.generate(_sample_request())
            assert exc_429.value.retryable is True
            assert exc_429.value.status_code == 429
            assert exc_429.value.retry_after_seconds == 12.0

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler_429_body)) as c429_body:
            prov = GroqProvider(api_key="k", client=c429_body)
            with pytest.raises(ProviderError) as exc_429_body:
                await prov.generate(_sample_request())
            assert exc_429_body.value.retry_after_seconds == 4.5375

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


def test_provider_schema_adapter_groq_and_gemini() -> None:
    raw_schema = JudgeOutputSchema.model_json_schema()

    groq_schema = provider_schema("groq", raw_schema)
    assert "$defs" not in groq_schema
    assert groq_schema["additionalProperties"] is False
    assert list(groq_schema["properties"].keys()) == [
        "answer_1_scores",
        "answer_2_scores",
        "proposed_winner",
        "justification",
    ]
    ans1_schema = groq_schema["properties"]["answer_1_scores"]
    assert "$ref" not in ans1_schema
    assert ans1_schema["additionalProperties"] is False
    assert list(ans1_schema["properties"].keys()) == [
        "correctness",
        "completeness",
        "clarity",
        "has_critical_error",
    ]
    assert "has_critical_error" in ans1_schema["required"]
    assert ans1_schema["required"] == [
        "correctness",
        "completeness",
        "clarity",
        "has_critical_error",
    ]

    gemini_schema = provider_schema("gemini", raw_schema)
    serialized = json.dumps(gemini_schema)
    assert "$defs" not in serialized
    assert "$ref" not in serialized
    assert "additionalProperties" not in serialized
    assert "has_critical_error" in gemini_schema["properties"]["answer_1_scores"]["required"]

    with pytest.raises(ValueError, match="Unsupported external"):
        provider_schema("groq", {"type": "object", "properties": {"x": {"$ref": "https://x/a"}}})

    with pytest.raises(ValueError, match="Cyclic"):
        provider_schema(
            "groq",
            {
                "$defs": {"A": {"type": "object", "properties": {"b": {"$ref": "#/$defs/A"}}}},
                "type": "object",
                "properties": {"a": {"$ref": "#/$defs/A"}},
            },
        )


def test_gemini_and_executor_model_version_tracking_and_allowlist(tmp_path: Path) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-3.5-flash-lite",
                "candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
            },
        )

    db = AuditDatabase(tmp_path / "ver.db")
    db.create_run(run_id="r_ver", run_type="test", config_snapshot={})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            prov = GeminiProvider(api_key="gem-key", client=client)
            strict_cfg = ModelConfig(
                provider="gemini",
                model_id="gemini-2.5-flash",
                model_family="gemini",
                strict_model_version=True,
                verified_at="2026-12-03",
                docs_url="https://example.com",
            )
            executor = ResilientExecutor(db=db, cache=ResponseCache(db))
            req = ProviderRequest(
                model_id="gemini-2.5-flash",
                messages=[Message(role="user", content="hi")],
            )
            with pytest.raises(ProviderError, match="differs from allowed model IDs"):
                await executor.execute(
                    provider=prov,
                    request=req,
                    purpose="preflight",
                    run_id="r_ver",
                    model_cfg=strict_cfg,
                )

            allow_cfg = strict_cfg.model_copy(
                update={"allowed_model_versions": ["gemini-3.5-flash-lite"]}
            )
            res = await executor.execute(
                provider=prov,
                request=req,
                purpose="preflight",
                run_id="r_ver",
                model_cfg=allow_cfg,
            )
            assert res.response.model_id == "gemini-2.5-flash"
            assert res.response.returned_model_version == "gemini-3.5-flash-lite"

            # Subsequent call with same allow_cfg hits cache
            cached_res = await executor.execute(
                provider=prov,
                request=req,
                purpose="preflight",
                run_id="r_ver",
                model_cfg=allow_cfg,
            )
            assert cached_res.cache_hit is True
            assert cached_res.response.returned_model_version == "gemini-3.5-flash-lite"

    asyncio.run(run())


@pytest.mark.live
def test_live_provider_strict_schema_and_version_contract() -> None:
    """Opt-in live contract check (excluded from default offline pytest runs)."""
    load_dotenv()
    cfg = load_app_config(Path("configs/providers.yaml"), Path("configs/models.yaml"))
    schema_raw = JudgeOutputSchema.model_json_schema()

    async def _run_role(role: str) -> None:
        model_cfg, provider_cfg = cfg.get_role_model(role)
        provider = build_provider(provider_cfg)
        req = ProviderRequest(
            model_id=model_cfg.model_id,
            messages=[
                Message(
                    role="user",
                    content=(
                        "Return valid JSON evaluating Answer 1='good' vs Answer 2='bad'. "
                        "Use answer_1_scores correctness=2, completeness=2, clarity=2, "
                        "has_critical_error=false; answer_2_scores correctness=0, "
                        "completeness=1, clarity=1, has_critical_error=false; "
                        "proposed_winner='1'; justification='ok'."
                    ),
                )
            ],
            temperature=0.0,
            max_tokens=512,
            json_mode=model_cfg.supports_json_mode,
            json_schema=provider_schema(provider.provider_name, schema_raw),
        )
        resp = await provider.generate(req)
        assert resp.text.strip()
        assert resp.returned_model_version is not None

    asyncio.run(_run_role("judge_a"))
    asyncio.run(_run_role("judge_c"))


def test_groq_retry_after_ms_s_header_and_daily_quota_fail_fast() -> None:
    cfg = load_app_config(Path("configs/providers.yaml"), Path("configs/models.yaml"))
    qwen_cfg, _ = cfg.get_model("groq_qwen3_27b")
    assert qwen_cfg.otpm_limit == 950
    assert qwen_cfg.max_concurrency == 1
    assert qwen_cfg.max_output_tokens == 600

    def handler_ms(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            text=(
                '{"error":{"message":"Rate limit reached for model `qwen/qwen3.8-27b` '
                "on output tokens per minute (OTPM): Limit 1000, Used 122, Requested 891. "
                'Please try again in 779.999999ms."}}'
            ),
        )

    def handler_s(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            text='{"error":{"message":"Rate limit reached. Please try again in 12.5s."}}',
        )

    def handler_header(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"Retry-After": "5"},
            text='{"error":{"message":"Please try again in 779.999999ms."}}',
        )

    def handler_tpd(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            text=(
                '{"error":{"message":"Rate limit reached on tokens per day (TPD): '
                'Limit 100000, Used 100000. Please try again in 1h2m."}}'
            ),
        )

    def handler_rpd(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            text='{"error":{"message":"Rate limit reached on requests per day (RPD)."}}',
        )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler_ms)) as c_ms:
            prov = GroqProvider(api_key="k", client=c_ms)
            with pytest.raises(ProviderError) as exc_ms:
                await prov.generate(_sample_request())
            assert exc_ms.value.retryable is True
            assert exc_ms.value.retry_after_seconds == pytest.approx(0.779999999)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler_s)) as c_s:
            prov = GroqProvider(api_key="k", client=c_s)
            with pytest.raises(ProviderError) as exc_s:
                await prov.generate(_sample_request())
            assert exc_s.value.retryable is True
            assert exc_s.value.retry_after_seconds == pytest.approx(12.5)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler_header)) as c_hdr:
            prov = GroqProvider(api_key="k", client=c_hdr)
            with pytest.raises(ProviderError) as exc_hdr:
                await prov.generate(_sample_request())
            assert exc_hdr.value.retryable is True
            assert exc_hdr.value.retry_after_seconds == pytest.approx(5.0)

        for handler in (handler_tpd, handler_rpd):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c_daily:
                prov = GroqProvider(api_key="k", client=c_daily)
                with pytest.raises(ProviderError) as exc_daily:
                    await prov.generate(_sample_request())
                assert exc_daily.value.status_code == 429
                assert exc_daily.value.retryable is False

    asyncio.run(run())


def test_groq_qwen_structured_output_disables_reasoning() -> None:
    prov = GroqProvider(api_key="test-key")
    qwen_json_req = ProviderRequest(
        model_id="qwen/qwen3.8-27b",
        messages=[Message(role="user", content="Evaluate")],
        json_mode=True,
        json_schema={"type": "object", "properties": {}, "additionalProperties": False},
    )
    qwen_text_req = ProviderRequest(
        model_id="qwen/qwen3.8-27b",
        messages=[Message(role="user", content="Answer")],
        json_mode=False,
    )
    gpt_oss_req = ProviderRequest(
        model_id="openai/gpt-oss-120b",
        messages=[Message(role="user", content="Evaluate")],
        json_mode=True,
        json_schema={"type": "object", "properties": {}, "additionalProperties": False},
    )

    assert prov.build_payload(qwen_json_req)["reasoning_effort"] == "none"
    assert "reasoning_effort" not in prov.build_payload(qwen_text_req)
    assert "reasoning_effort" not in prov.build_payload(gpt_oss_req)
