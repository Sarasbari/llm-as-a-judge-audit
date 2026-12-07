"""Resilient async executor with caching, budget caps, retries, and telemetry."""

import asyncio
import random
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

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

    max_attempts: int = 8
    base_delay_seconds: float = 2.0
    max_delay_seconds: float = 65.0


@dataclass(frozen=True)
class ExecutionResult:
    """Outcome returned by ResilientExecutor."""

    response: NormalizedResponse
    cache_hit: bool
    attempts: int
    estimated_cost_usd: float | None


def compute_backoff_delay(
    *,
    attempt: int,
    base_delay_seconds: float,
    max_delay_seconds: float,
    retry_after_seconds: float | None = None,
    rng: random.Random | None = None,
    retry_after_jitter_seconds: float = 0.0,
    min_backoff_on_retry_after: bool = False,
) -> float:
    """Compute retry delay respecting Retry-After + jitter or exponential backoff."""
    generator = rng or random.Random()
    capped = min(max_delay_seconds, base_delay_seconds * float(2 ** max(0, attempt - 1)))
    exp_backoff = float(capped * generator.uniform(0.5, 1.0))
    if retry_after_seconds is not None:
        jitter = (
            float(generator.uniform(0.0, retry_after_jitter_seconds))
            if retry_after_jitter_seconds > 0.0
            else 0.0
        )
        hinted = max(0.0, retry_after_seconds + jitter)
        return max(hinted, exp_backoff) if min_backoff_on_retry_after else hinted
    return exp_backoff


def estimate_cost_usd(
    *,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    model_cfg: ModelConfig | None,
) -> float | None:
    """Estimate USD cost from token counts and configured per-1M token pricing."""
    if model_cfg is None:
        return 0.0
    if model_cfg.input_cost_per_1m_usd is None or model_cfg.output_cost_per_1m_usd is None:
        return None
    in_cost = ((prompt_tokens or 0) / 1_000_000.0) * model_cfg.input_cost_per_1m_usd
    out_cost = ((completion_tokens or 0) / 1_000_000.0) * model_cfg.output_cost_per_1m_usd
    return in_cost + out_cost


def is_allowed_model_version(
    *,
    requested_model_id: str,
    returned_model_version: str | None,
    model_cfg: ModelConfig | None,
) -> bool:
    """Check whether returned_model_version satisfies configured pinning / allow-list policy."""
    if model_cfg is None:
        return True
    if not model_cfg.strict_model_version and not model_cfg.allowed_model_versions:
        return True
    if not returned_model_version:
        return False
    allowed = {requested_model_id, *model_cfg.allowed_model_versions}
    return returned_model_version in allowed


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
        self._budget_lock = asyncio.Lock()
        self._inflight_by_run: dict[str, int] = defaultdict(int)

    def _has_budget_caps(self) -> bool:
        return (
            self._budget.max_requests is not None
            or self._budget.max_total_tokens is not None
            or self._budget.max_cost_usd is not None
        )

    async def _reserve_budget_slot(self, run_id: str | None) -> None:
        if run_id is None or not self._has_budget_caps():
            return
        async with self._budget_lock:
            totals = await self._db.a_get_run_usage_totals(run_id)
            inflight = self._inflight_by_run[run_id]
            if (
                self._budget.max_requests is not None
                and totals["network_calls"] + inflight >= self._budget.max_requests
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
            self._inflight_by_run[run_id] = inflight + 1

    async def _release_budget_slot(self, run_id: str | None) -> None:
        if run_id is None or not self._has_budget_caps():
            return
        async with self._budget_lock:
            current = self._inflight_by_run.get(run_id, 0)
            if current > 0:
                self._inflight_by_run[run_id] = current - 1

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
        estimated_output_tokens = request.max_tokens
        estimated_request_tokens = estimated_output_tokens + sum(
            max(1, (len(message.content) + 3) // 4) for message in request.messages
        )
        extra_params: dict[str, Any] | None = None
        if model_cfg is not None and (
            model_cfg.strict_model_version or model_cfg.allowed_model_versions
        ):
            extra_params = {
                "strict_model_version": model_cfg.strict_model_version,
                "allowed_model_versions": sorted(
                    {request.model_id, *model_cfg.allowed_model_versions}
                ),
            }

        cache_key = compute_cache_key(
            provider=provider.provider_name,
            request=request,
            prompt_version=prompt_version,
            schema_version=schema_version,
            extra_params=extra_params,
        )

        if not bypass_cache:
            cached = await self._cache.aget(cache_key)
            if cached is not None and is_allowed_model_version(
                requested_model_id=request.model_id,
                returned_model_version=cached.returned_model_version,
                model_cfg=model_cfg,
            ):
                await self._db.a_record_model_call(
                    run_id=run_id,
                    item_id=item_id,
                    purpose=purpose,
                    provider=cached.provider,
                    model_id=cached.model_id,
                    returned_model_version=cached.returned_model_version,
                    attempt_number=0,
                    cache_hit=True,
                    status="cache_hit",
                    latency_ms=0.0,
                    prompt_tokens=cached.prompt_tokens,
                    completion_tokens=cached.completion_tokens,
                    estimated_cost_usd=0.0,
                    cost_known=True,
                    request_id=cached.request_id,
                )
                return ExecutionResult(
                    response=cached,
                    cache_hit=True,
                    attempts=0,
                    estimated_cost_usd=0.0,
                )

        for attempt in range(1, self._retry.max_attempts + 1):
            await self._reserve_budget_slot(run_id)
            released = False
            try:
                try:
                    if self._rate_limiter is not None:
                        async with self._rate_limiter.slot(
                            estimated_tokens=estimated_request_tokens,
                            estimated_output_tokens=estimated_output_tokens,
                        ):
                            response = await provider.generate(request)
                    else:
                        response = await provider.generate(request)
                except ProviderError as exc:
                    await self._db.a_record_model_call(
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
                        estimated_cost_usd=0.0,
                        cost_known=True,
                        error_message=str(exc),
                    )
                    await self._release_budget_slot(run_id)
                    released = True
                    if not exc.retryable or attempt >= self._retry.max_attempts:
                        raise
                    is_rate_limit = exc.status_code == 429
                    delay = compute_backoff_delay(
                        attempt=attempt,
                        base_delay_seconds=self._retry.base_delay_seconds,
                        max_delay_seconds=self._retry.max_delay_seconds,
                        retry_after_seconds=exc.retry_after_seconds,
                        rng=self._rng,
                        retry_after_jitter_seconds=0.25 if is_rate_limit else 0.0,
                        min_backoff_on_retry_after=is_rate_limit,
                    )
                    if is_rate_limit and self._rate_limiter is not None:
                        await self._rate_limiter.trigger_cooldown(delay)
                    await self._sleep(delay)
                    continue

                if self._rate_limiter is not None:
                    actual_output = response.completion_tokens
                    output_refund = (
                        max(0, estimated_output_tokens - actual_output)
                        if actual_output is not None
                        else 0
                    )
                    actual_total = (
                        (response.prompt_tokens + response.completion_tokens)
                        if response.prompt_tokens is not None
                        and response.completion_tokens is not None
                        else None
                    )
                    total_refund = (
                        max(0, estimated_request_tokens - actual_total)
                        if actual_total is not None
                        else 0
                    )
                    if total_refund > 0 or output_refund > 0:
                        await self._rate_limiter.refund_token_budget(
                            total_refund=total_refund,
                            output_refund=output_refund,
                        )

                cost_usd = estimate_cost_usd(
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                    model_cfg=model_cfg,
                )
                if not is_allowed_model_version(
                    requested_model_id=request.model_id,
                    returned_model_version=response.returned_model_version,
                    model_cfg=model_cfg,
                ):
                    mismatch_msg = (
                        f"Returned model version '{response.returned_model_version}' "
                        f"differs from allowed model IDs for '{request.model_id}'"
                    )
                    await self._db.a_record_model_call(
                        run_id=run_id,
                        item_id=item_id,
                        purpose=purpose,
                        provider=response.provider,
                        model_id=request.model_id,
                        returned_model_version=response.returned_model_version,
                        attempt_number=attempt,
                        cache_hit=False,
                        status="model_mismatch",
                        status_code=200,
                        prompt_tokens=response.prompt_tokens,
                        completion_tokens=response.completion_tokens,
                        latency_ms=response.latency_ms,
                        estimated_cost_usd=cost_usd,
                        cost_known=cost_usd is not None,
                        request_id=response.request_id,
                        error_message=mismatch_msg,
                    )
                    raise ProviderError(
                        provider=provider.provider_name,
                        message=mismatch_msg,
                        retryable=False,
                    )

                await self._db.a_record_model_call(
                    run_id=run_id,
                    item_id=item_id,
                    purpose=purpose,
                    provider=response.provider,
                    model_id=request.model_id,
                    returned_model_version=response.returned_model_version,
                    attempt_number=attempt,
                    cache_hit=False,
                    status="success",
                    status_code=200,
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                    latency_ms=response.latency_ms,
                    estimated_cost_usd=cost_usd,
                    cost_known=cost_usd is not None,
                    request_id=response.request_id,
                )
            finally:
                if not released:
                    await self._release_budget_slot(run_id)

            if not bypass_cache:
                await self._cache.aput(cache_key, response)

            return ExecutionResult(
                response=response,
                cache_hit=False,
                attempts=attempt,
                estimated_cost_usd=cost_usd,
            )

        raise RuntimeError("Unreachable retry loop termination")
