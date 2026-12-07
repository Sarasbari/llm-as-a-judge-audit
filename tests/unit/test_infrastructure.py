"""Unit tests for canonical SHA-256 cache keys, rate limiter, backoff, and cost math."""

import asyncio
import random

from judge_audit.config import ModelConfig
from judge_audit.infrastructure.cache import compute_cache_key
from judge_audit.infrastructure.executor import compute_backoff_delay, estimate_cost_usd
from judge_audit.infrastructure.rate_limiter import AsyncRateLimiter
from judge_audit.providers.base import Message, ProviderRequest


def _req(temp: float = 0.0, schema: dict | None = None) -> ProviderRequest:
    return ProviderRequest(
        model_id="m1",
        messages=[Message(role="user", content="Hello")],
        temperature=temp,
        max_tokens=100,
        json_mode=True,
        json_schema=schema,
    )


def test_compute_cache_key_is_canonical_and_sensitive_to_changes() -> None:
    k1 = compute_cache_key(
        provider="groq",
        request=_req(schema={"a": 1, "b": 2}),
        prompt_version="1.0",
    )
    k2 = compute_cache_key(
        provider="groq",
        request=_req(schema={"b": 2, "a": 1}),
        prompt_version="1.0",
    )
    k3 = compute_cache_key(
        provider="groq",
        request=_req(schema={"a": 1, "b": 2}),
        prompt_version="1.1",
    )
    k4 = compute_cache_key(
        provider="groq",
        request=_req(temp=0.2, schema={"a": 1, "b": 2}),
        prompt_version="1.0",
    )

    assert k1 == k2
    assert len(k1) == 64
    assert k1 != k3
    assert k1 != k4


def test_compute_backoff_delay_respects_retry_after_and_jitter_bounds() -> None:
    assert (
        compute_backoff_delay(
            attempt=2,
            base_delay_seconds=1.0,
            max_delay_seconds=10.0,
            retry_after_seconds=7.5,
        )
        == 7.5
    )

    rng = random.Random(42)
    delay = compute_backoff_delay(
        attempt=3,
        base_delay_seconds=1.0,
        max_delay_seconds=10.0,
        rng=rng,
    )
    # attempt=3 -> cap = min(10.0, 1.0 * 4) = 4.0 -> equal jitter in [2.0, 4.0]
    assert 2.0 <= delay <= 4.0


def test_async_rate_limiter_paces_when_bucket_empty() -> None:
    now = [0.0]
    sleeps: list[float] = []

    def fake_clock() -> float:
        return now[0]

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    limiter = AsyncRateLimiter(
        max_concurrency=1,
        rpm=60,
        clock_fn=fake_clock,
        sleep_fn=fake_sleep,
    )

    async def run() -> None:
        async with limiter.slot():
            pass
        async with limiter.slot():
            pass

    asyncio.run(run())
    assert len(sleeps) == 1
    assert sleeps[0] == 1.0


def test_async_rate_limiter_reserves_tpm_budget() -> None:
    now = [0.0]
    sleeps: list[float] = []

    def fake_clock() -> float:
        return now[0]

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    limiter = AsyncRateLimiter(
        max_concurrency=1,
        rpm=60,
        tpm=120,
        clock_fn=fake_clock,
        sleep_fn=fake_sleep,
    )

    async def run() -> None:
        async with limiter.slot(estimated_tokens=100):
            pass
        async with limiter.slot(estimated_tokens=100):
            pass

    asyncio.run(run())
    assert sum(sleeps) == 40.0


def test_estimate_cost_usd() -> None:
    cfg = ModelConfig(
        provider="groq",
        model_id="m1",
        model_family="f1",
        input_cost_per_1m_usd=2.0,
        output_cost_per_1m_usd=6.0,
        verified_at="2026-12-03",
        docs_url="https://example.com",
    )
    cost = estimate_cost_usd(prompt_tokens=500_000, completion_tokens=250_000, model_cfg=cfg)
    assert cost == 2.5


def test_async_rate_limiter_otpm_reservation_refund_and_cooldown() -> None:
    now = [0.0]
    sleeps: list[float] = []

    def fake_clock() -> float:
        return now[0]

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    limiter = AsyncRateLimiter(
        max_concurrency=2,
        rpm=60,
        otpm=950,
        clock_fn=fake_clock,
        sleep_fn=fake_sleep,
    )

    async def run() -> None:
        # Reserve 600 of 950 -> leaves 350; refund 450 (actual=150) -> restores to 800
        async with limiter.slot(estimated_tokens=700, estimated_output_tokens=600):
            pass
        await limiter.refund_token_budget(output_refund=450)

        # Next 600-token reservation fits immediately without sleeping for OTPM reset
        now[0] += 1.0  # advance 1s for RPM=60 token refill
        async with limiter.slot(estimated_tokens=700, estimated_output_tokens=600):
            pass
        assert sleeps == []

        # Trigger shared 2.5s cooldown; next slot waits 2.5s
        await limiter.trigger_cooldown(2.5)
        async with limiter.slot(estimated_tokens=100, estimated_output_tokens=100):
            pass
        assert sleeps == [2.5]

    asyncio.run(run())
