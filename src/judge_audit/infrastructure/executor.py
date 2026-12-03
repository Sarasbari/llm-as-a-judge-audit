"""Resilient async executor with caching, budget caps, retries, and telemetry."""

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from judge_audit.config import ModelConfig
from judge_audit.infrastructure.cache import ResponseCache, compute_cache_key
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.rate_limiter import AsyncRateLimiter
from judge_audit.providers.base import (
    LLMProvider,
    NormalizedResponse,
    ProviderError,
    ProviderRequest,
)


class BudgetExceededError(Exception):
    """Raised when a configured request, token, or USD spend cap is reached."""


@dataclass(frozen=True)
class BudgetConfig:
    """Optional hard limits for a single experiment run."""

    max_requests: int | None = None
    max_total_tokens: int | None = None
    max_cost_usd: float | None = None


@dataclass(frozen=True)
class RetryConfig:
    """Exponential backoff configuration for retryable provider errors."""

    max_attempts: int = 4
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0


@dataclass(frozen=True)
class ExecutionResult:
    """Outcome returned by ResilientExecutor."""

    response: NormalizedResponse
    cache_hit: bool
    attempts: int
    estimated_cost_usd: float


def compute_backoff_delay(
    *,
    attempt: int,
    base_delay_seconds: float,
    max_delay_seconds: float,
    retry_after_seconds: float | None = None,
    rng: random.Random | None = None,
) -> float:
    """Compute retry delay respecting Retry-After or equal-jitter exponential backoff."""
    if retry_after_seconds is not None:
        return max(0.0, retry_after_seconds)
    generator = rng or random.Random()
    capped = min(max_delay_seconds, base_delay_seconds * (2 ** max(0, attempt - 1)))
    return capped * generator.uniform(0.5, 1.0)


def estimate_cost_usd(
    *,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    model_cfg: ModelConfig | None,
) -> float:
    """Estimate USD cost from token counts and configured per-1M token pricing."""
    if model_cfg is None:
        return 0.0
    in_cost = ((prompt_tokens or 0) / 1_000_000.0) * model_cfg.input_cost_per_1m_usd
    out_cost = ((completion_tokens or 0) / 1_000_000.0) * model_cfg.output_cost_per_1m_usd
    return in_cost + out_cost


class ResilientExecutor:
    """Coordinates caching, budget enforcement, rate limiting, retries, and telemetry."""

    def __init__(
        self,
        *,
        db: AuditDatabase,
        cache: ResponseCache,
        rate_limiter: AsyncRateLimiter | None = None,
        retry_config: RetryConfig | None = None,
        budget_config: BudgetConfig | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self._db = db
        self._cache = cache
        self._rate_limiter = rate_limiter
        self._retry = retry_config or RetryConfig()
        self._budget = budget_config or BudgetConfig()
        self._sleep = sleep_fn
        self._rng = rng or random.Random()

    def _check_budget(self, run_id: str | None) -> None:
        if run_id is None:
            return
        totals = self._db.get_run_usage_totals(run_id)
        if (
            self._budget.max_requests is not None
            and totals["network_calls"] >= self._budget.max_requests
        ):
            raise BudgetExceededError(
                f"Max network requests reached ({self._budget.max_requests}) for run {run_id}"
            )
        if (
            self._budget.max_total_tokens is not None
            and totals["total_tokens"] >= self._budget.max_total_tokens
        ):
            raise BudgetExceededError(
                f"Max total tokens reached ({self._budget.max_total_tokens}) for run {run_id}"
            )
        if (
            self._budget.max_cost_usd is not None
            and totals["total_cost_usd"] >= self._budget.max_cost_usd
        ):
            raise BudgetExceededError(
                f"Max cost USD reached ({self._budget.max_cost_usd}) for run {run_id}"
            )

    async def execute(
        self,
        *,
        provider: LLMProvider,
        request: ProviderRequest,
        purpose: str,
        run_id: str | None = None,
        item_id: str | None = None,
        model_cfg: ModelConfig | None = None,
        prompt_version: str = "1.0",
        schema_version: str = "1.0",
        bypass_cache: bool = False,
    ) -> ExecutionResult:
        """Execute a provider request with cache, budget, rate limit, and retry handling."""
        cache_key = compute_cache_key(
            provider=provider.provider_name,
            request=request,
            prompt_version=prompt_version,
            schema_version=schema_version,
        )

        if not bypass_cache:
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._db.record_model_call(
                    run_id=run_id,
                    item_id=item_id,
                    purpose=purpose,
                    provider=cached.provider,
                    model_id=cached.model_id,
                    attempt_number=0,
                    cache_hit=True,
                    status="cache_hit",
                    latency_ms=0.0,
                    prompt_tokens=cached.prompt_tokens,
                    completion_tokens=cached.completion_tokens,
                    estimated_cost_usd=0.0,
                    request_id=cached.request_id,
                )
                return ExecutionResult(
                    response=cached,
                    cache_hit=True,
                    attempts=0,
                    estimated_cost_usd=0.0,
                )

        for attempt in range(1, self._retry.max_attempts + 1):
            self._check_budget(run_id)
            try:
                if self._rate_limiter is not None:
                    async with self._rate_limiter.slot():
                        response = await provider.generate(request)
                else:
                    response = await provider.generate(request)
            except ProviderError as exc:
                self._db.record_model_call(
                    run_id=run_id,
                    item_id=item_id,
                    purpose=purpose,
                    provider=provider.provider_name,
                    model_id=request.model_id,
                    attempt_number=attempt,
                    cache_hit=False,
                    status="error",
                    status_code=exc.status_code,
                    latency_ms=0.0,
                    error_message=str(exc),
                )
                if not exc.retryable or attempt >= self._retry.max_attempts:
                    raise
                delay = compute_backoff_delay(
                    attempt=attempt,
                    base_delay_seconds=self._retry.base_delay_seconds,
                    max_delay_seconds=self._retry.max_delay_seconds,
                    retry_after_seconds=exc.retry_after_seconds,
                    rng=self._rng,
                )
                await self._sleep(delay)
                continue

            cost_usd = estimate_cost_usd(
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                model_cfg=model_cfg,
            )
            self._db.record_model_call(
                run_id=run_id,
                item_id=item_id,
                purpose=purpose,
                provider=response.provider,
                model_id=response.model_id,
                attempt_number=attempt,
                cache_hit=False,
                status="success",
                status_code=200,
                prompt_tokens=response.prompt_tokens,
                completion_tokens=response.completion_tokens,
                latency_ms=response.latency_ms,
                estimated_cost_usd=cost_usd,
                request_id=response.request_id,
            )
            if not bypass_cache:
                self._cache.put(cache_key, response)

            return ExecutionResult(
                response=response,
                cache_hit=False,
                attempts=attempt,
                estimated_cost_usd=cost_usd,
            )

        raise RuntimeError("Unreachable retry loop termination")

