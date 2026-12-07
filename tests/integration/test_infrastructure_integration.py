"""Integration tests for SQLite persistence, caching, retries, budgets, and resume."""

import asyncio
from pathlib import Path

import pytest

from judge_audit.infrastructure.cache import ResponseCache
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import (
    BudgetConfig,
    BudgetExceededError,
    ResilientExecutor,
    RetryConfig,
)
from judge_audit.providers.base import (
    Message,
    NormalizedResponse,
    ProviderError,
    ProviderRequest,
)


class ScriptedProvider:
    """Fake async provider that yields scripted exceptions or NormalizedResponses."""

    provider_name = "mock"

    def __init__(self, outcomes: list[ProviderError | str]) -> None:
        self._outcomes = list(outcomes)
        self.call_count = 0

    async def generate(self, request: ProviderRequest) -> NormalizedResponse:
        self.call_count += 1
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, ProviderError):
            raise outcome
        return NormalizedResponse(
            text=outcome,
            provider=self.provider_name,
            model_id=request.model_id,
            prompt_tokens=20,
            completion_tokens=10,
            latency_ms=5.0,
            request_id=f"req-{self.call_count}",
            finish_reason="stop",
        )


def _req(prompt: str = "hello") -> ProviderRequest:
    return ProviderRequest(
        model_id="mock-model",
        messages=[Message(role="user", content=prompt)],
    )


async def _noop_sleep(_: float) -> None:
    return None


def test_retries_transient_errors_and_logs_every_attempt(tmp_path: Path) -> None:
    db = AuditDatabase(tmp_path / "audit.db")
    db.create_run(run_id="run_1", run_type="test", config_snapshot={"k": "v"})
    cache = ResponseCache(db)

    provider = ScriptedProvider(
        [
            ProviderError(provider="mock", status_code=429, message="429", retryable=True),
            ProviderError(provider="mock", status_code=503, message="503", retryable=True),
            '{"winner": "A"}',
        ]
    )
    executor = ResilientExecutor(
        db=db,
        cache=cache,
        retry_config=RetryConfig(max_attempts=4, base_delay_seconds=0.01),
        sleep_fn=_noop_sleep,
    )

    result = asyncio.run(
        executor.execute(provider=provider, request=_req(), purpose="judge", run_id="run_1")
    )
    assert result.response.text == '{"winner": "A"}'
    assert result.attempts == 3
    assert result.cache_hit is False
    assert provider.call_count == 3

    totals = db.get_run_usage_totals("run_1")
    assert totals["network_calls"] == 3.0


def test_permanent_error_does_not_retry(tmp_path: Path) -> None:
    db = AuditDatabase(tmp_path / "audit.db")
    db.create_run(run_id="run_perm", run_type="test", config_snapshot={})
    provider = ScriptedProvider(
        [ProviderError(provider="mock", status_code=401, message="bad key", retryable=False)]
    )
    executor = ResilientExecutor(db=db, cache=ResponseCache(db), sleep_fn=_noop_sleep)

    with pytest.raises(ProviderError) as exc:
        asyncio.run(
            executor.execute(provider=provider, request=_req(), purpose="judge", run_id="run_perm")
        )
    assert exc.value.status_code == 401
    assert provider.call_count == 1


def test_cache_hit_skips_provider_and_bypass_cache_calls_again(tmp_path: Path) -> None:
    db = AuditDatabase(tmp_path / "audit.db")
    db.create_run(run_id="run_cache", run_type="test", config_snapshot={})
    provider = ScriptedProvider(["first", "second"])
    executor = ResilientExecutor(db=db, cache=ResponseCache(db), sleep_fn=_noop_sleep)

    r1 = asyncio.run(
        executor.execute(provider=provider, request=_req("q1"), purpose="judge", run_id="run_cache")
    )
    r2 = asyncio.run(
        executor.execute(provider=provider, request=_req("q1"), purpose="judge", run_id="run_cache")
    )
    r3 = asyncio.run(
        executor.execute(
            provider=provider,
            request=_req("q1"),
            purpose="repeatability",
            run_id="run_cache",
            bypass_cache=True,
        )
    )

    assert r1.cache_hit is False and r1.response.text == "first"
    assert r2.cache_hit is True and r2.response.text == "first"
    assert r3.cache_hit is False and r3.response.text == "second"
    assert provider.call_count == 2


def test_budget_cap_and_run_recovery(tmp_path: Path) -> None:
    db = AuditDatabase(tmp_path / "audit.db")
    db.create_run(run_id="run_rec", run_type="generate", config_snapshot={})
    for idx in range(1, 5):
        db.upsert_item(item_id=f"item_{idx}", track="track_a", payload={"q": idx})

    # Simulate partial run completing items 1 and 2
    db.save_candidate_response(
        run_id="run_rec",
        item_id="item_1",
        role="generator_a",
        model_key="mock_a",
        model_id="mock",
        response_text="ans_1",
    )
    db.save_candidate_response(
        run_id="run_rec",
        item_id="item_2",
        role="generator_a",
        model_key="mock_a",
        model_id="mock",
        response_text="ans_2",
    )

    completed = db.get_completed_candidate_items(run_id="run_rec", role="generator_a")
    assert completed == {"item_1", "item_2"}

    # Verify budget cap halts at max_requests=1
    provider = ScriptedProvider(["ok1", "ok2"])
    executor = ResilientExecutor(
        db=db,
        cache=ResponseCache(db),
        budget_config=BudgetConfig(max_requests=1),
        sleep_fn=_noop_sleep,
    )
    asyncio.run(
        executor.execute(provider=provider, request=_req("p1"), purpose="gen", run_id="run_rec")
    )
    with pytest.raises(BudgetExceededError, match="Max network requests reached"):
        asyncio.run(
            executor.execute(provider=provider, request=_req("p2"), purpose="gen", run_id="run_rec")
        )


def test_concurrent_budget_cap_prevents_race(tmp_path: Path) -> None:
    class SlowProvider:
        provider_name = "mock"

        def __init__(self) -> None:
            self.call_count = 0

        async def generate(self, request: ProviderRequest) -> NormalizedResponse:
            self.call_count += 1
            await asyncio.sleep(0.02)
            return NormalizedResponse(
                text="ok",
                provider=self.provider_name,
                model_id=request.model_id,
                returned_model_version=request.model_id,
                prompt_tokens=5,
                completion_tokens=5,
                latency_ms=20.0,
            )

    db = AuditDatabase(tmp_path / "race.db")
    db.create_run(run_id="run_race", run_type="test", config_snapshot={})
    provider = SlowProvider()
    executor = ResilientExecutor(
        db=db,
        cache=ResponseCache(db),
        budget_config=BudgetConfig(max_requests=3),
        sleep_fn=_noop_sleep,
    )

    async def run_all() -> list[str | BaseException]:
        tasks = [
            executor.execute(
                provider=provider,
                request=_req(f"prompt_{i}"),
                purpose="judge:judge_c:baseline",
                run_id="run_race",
            )
            for i in range(12)
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        return ["ok" if not isinstance(r, BaseException) else type(r).__name__ for r in results]

    outcomes = asyncio.run(run_all())
    assert provider.call_count == 3
    assert outcomes.count("ok") == 3
    assert outcomes.count("BudgetExceededError") == 9


def test_bounded_concurrency_and_sqlite_stress(tmp_path: Path) -> None:
    import json

    from judge_audit.config import load_app_config
    from judge_audit.evaluation.judge import load_prompt_template, run_judge_batch

    cfg = load_app_config(Path("configs/providers.yaml"), Path("configs/models.yaml"))
    model_cfg, _ = cfg.get_model("mock_model_a")
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))

    class ConcurrencyTrackerProvider:
        provider_name = "mock"

        def __init__(self) -> None:
            self.in_flight = 0
            self.peak = 0

        async def generate(self, request: ProviderRequest) -> NormalizedResponse:
            self.in_flight += 1
            self.peak = max(self.peak, self.in_flight)
            await asyncio.sleep(0.015)
            self.in_flight -= 1
            return NormalizedResponse(
                text=json.dumps(
                    {
                        "answer_1_scores": {
                            "correctness": 2,
                            "completeness": 2,
                            "clarity": 2,
                            "has_critical_error": False,
                        },
                        "answer_2_scores": {
                            "correctness": 1,
                            "completeness": 1,
                            "clarity": 1,
                            "has_critical_error": False,
                        },
                        "proposed_winner": "1",
                        "justification": "Concurrent test.",
                    }
                ),
                provider=self.provider_name,
                model_id=request.model_id,
                returned_model_version=request.model_id,
                prompt_tokens=10,
                completion_tokens=10,
                latency_ms=15.0,
            )

    db = AuditDatabase(tmp_path / "stress.db")
    db.create_run(run_id="run_stress", run_type="stress", config_snapshot={})
    for idx in range(20):
        db.upsert_item(item_id=f"s_{idx}", track="track_a", payload={"question": f"Q{idx}"})
        db.save_candidate_response(
            run_id="run_stress",
            item_id=f"s_{idx}",
            role="generator_a",
            model_key="m",
            model_id="m",
            response_text="A",
        )
        db.save_candidate_response(
            run_id="run_stress",
            item_id=f"s_{idx}",
            role="generator_b",
            model_key="m",
            model_id="m",
            response_text="B",
        )
    pairs = db.get_candidate_pairs_for_run("run_stress")
    provider = ConcurrencyTrackerProvider()
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))

    count = asyncio.run(
        run_judge_batch(
            run_id="run_stress",
            pairs=pairs,
            presentation_order=("A", "B"),
            judge_role="judge_c",
            condition="baseline",
            prompt_template=template,
            prompt_version="baseline_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            max_concurrency=4,
        )
    )
    assert count == 20
    assert 1 < provider.peak <= 4
    assert len(db.get_judge_evaluations(run_id="run_stress", judge_role="judge_c")) == 20


def test_unset_pricing_records_cost_unavailable(tmp_path: Path) -> None:
    from judge_audit.config import ModelConfig
    from judge_audit.infrastructure.executor import estimate_cost_usd

    unset_cfg = ModelConfig(
        provider="groq",
        model_id="m1",
        model_family="f1",
        input_cost_per_1m_usd=None,
        output_cost_per_1m_usd=None,
        verified_at="2026-12-03",
        docs_url="https://example.com",
    )
    assert estimate_cost_usd(prompt_tokens=1000, completion_tokens=500, model_cfg=unset_cfg) is None

    db = AuditDatabase(tmp_path / "cost.db")
    db.create_run(run_id="run_cost", run_type="test", config_snapshot={})
    provider = ScriptedProvider(["ok"])
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))
    res = asyncio.run(
        executor.execute(
            provider=provider,
            request=_req("p"),
            purpose="judge:judge_c:baseline",
            run_id="run_cost",
            model_cfg=unset_cfg,
        )
    )
    assert res.estimated_cost_usd is None
    totals = db.get_run_usage_totals("run_cost")
    assert totals["cost_available"] is False


def test_shared_429_cooldown_prevents_stampede_and_otpm_refund_works(tmp_path: Path) -> None:
    from judge_audit.infrastructure.rate_limiter import AsyncRateLimiter

    now = [0.0]
    sleeps: list[float] = []

    def fake_clock() -> float:
        return now[0]

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    class CooldownMockProvider:
        provider_name = "groq"

        def __init__(self) -> None:
            self.call_times: list[float] = []

        async def generate(self, request: ProviderRequest) -> NormalizedResponse:
            self.call_times.append(now[0])
            if len(self.call_times) == 1:
                raise ProviderError(
                    provider="groq",
                    status_code=429,
                    message="HTTP 429: OTPM Limit 1000. Please try again in 2000ms.",
                    retryable=True,
                    retry_after_seconds=2.0,
                )
            return NormalizedResponse(
                text="ok",
                provider=self.provider_name,
                model_id=request.model_id,
                returned_model_version=request.model_id,
                prompt_tokens=20,
                completion_tokens=100,
                latency_ms=5.0,
            )

    db = AuditDatabase(tmp_path / "cooldown.db")
    db.create_run(run_id="run_cd", run_type="test", config_snapshot={})
    limiter = AsyncRateLimiter(
        max_concurrency=2,
        rpm=60,
        otpm=950,
        clock_fn=fake_clock,
        sleep_fn=fake_sleep,
    )
    provider = CooldownMockProvider()
    executor = ResilientExecutor(
        db=db,
        cache=ResponseCache(db),
        rate_limiter=limiter,
        retry_config=RetryConfig(max_attempts=6, base_delay_seconds=1.0, max_delay_seconds=10.0),
        sleep_fn=fake_sleep,
    )

    async def run_concurrent() -> list[str]:
        t1 = asyncio.create_task(
            executor.execute(
                provider=provider,
                request=ProviderRequest(
                    model_id="qwen/qwen3.8-27b",
                    messages=[Message(role="user", content="Q1")],
                    max_tokens=600,
                ),
                purpose="generate:generator_b",
                run_id="run_cd",
            )
        )
        t2 = asyncio.create_task(
            executor.execute(
                provider=provider,
                request=ProviderRequest(
                    model_id="qwen/qwen3.8-27b",
                    messages=[Message(role="user", content="Q2")],
                    max_tokens=600,
                ),
                purpose="generate:generator_b",
                run_id="run_cd",
            )
        )
        results = await asyncio.gather(t1, t2)
        return [r.response.text for r in results]

    texts = asyncio.run(run_concurrent())
    assert texts == ["ok", "ok"]
    # First call hit 429 at t=0.0; shared cooldown (>=2.0s) ensured no retry/second call at t<2.0
    assert provider.call_times[0] == 0.0
    assert all(t >= 2.0 for t in provider.call_times[1:])
    assert any(s >= 2.0 for s in sleeps)


def test_daily_quota_429_fails_fast_without_retries(tmp_path: Path) -> None:
    db = AuditDatabase(tmp_path / "tpd.db")
    db.create_run(run_id="run_tpd", run_type="test", config_snapshot={})
    provider = ScriptedProvider(
        [
            ProviderError(
                provider="groq",
                status_code=429,
                message="HTTP 429: Rate limit reached on tokens per day (TPD).",
                retryable=False,
                retry_after_seconds=3600.0,
            )
        ]
    )
    executor = ResilientExecutor(
        db=db,
        cache=ResponseCache(db),
        retry_config=RetryConfig(max_attempts=8, base_delay_seconds=1.0),
        sleep_fn=_noop_sleep,
    )
    with pytest.raises(ProviderError, match="TPD"):
        asyncio.run(
            executor.execute(
                provider=provider,
                request=_req("tpd_q"),
                purpose="generate:generator_b",
                run_id="run_tpd",
            )
        )
    assert provider.call_count == 1
