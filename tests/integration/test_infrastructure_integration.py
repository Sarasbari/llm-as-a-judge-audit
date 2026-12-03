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
