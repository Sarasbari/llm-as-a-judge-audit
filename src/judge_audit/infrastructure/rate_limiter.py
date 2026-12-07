"""Async concurrency semaphore, RPM/TPM/OTPM token-bucket limiter, and shared cooldown."""

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager


class AsyncRateLimiter:
    """Combines max in-flight concurrency, RPM/TPM/OTPM buckets, and shared 429 cooldown."""

    def __init__(
        self,
        *,
        max_concurrency: int = 4,
        rpm: int = 30,
        tpm: int | None = None,
        otpm: int | None = None,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if max_concurrency <= 0:
            raise ValueError("max_concurrency must be positive")
        if rpm <= 0:
            raise ValueError("rpm must be positive")
        if tpm is not None and tpm <= 0:
            raise ValueError("tpm must be positive when configured")
        if otpm is not None and otpm <= 0:
            raise ValueError("otpm must be positive when configured")

        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._rpm = rpm
        self._refill_per_sec = rpm / 60.0
        self._capacity = float(min(rpm, max_concurrency))
        self._tokens = self._capacity

        self._tpm = tpm
        self._token_refill_per_sec = (tpm / 60.0) if tpm is not None else None
        self._token_capacity = float(tpm) if tpm is not None else None
        self._available_token_budget = self._token_capacity

        self._otpm = otpm
        self._output_refill_per_sec = (otpm / 60.0) if otpm is not None else None
        self._output_capacity = float(otpm) if otpm is not None else None
        self._available_output_budget = self._output_capacity

        self._clock = clock_fn
        self._sleep = sleep_fn
        now = self._clock()
        self._last_refill = now
        self._last_token_refill = now
        self._last_output_refill = now
        self._pause_until = 0.0
        self._lock = asyncio.Lock()

    async def trigger_cooldown(self, delay_seconds: float) -> None:
        """Pause all concurrent callers sharing this limiter until delay_seconds elapses."""
        if delay_seconds <= 0.0:
            return
        async with self._lock:
            target = self._clock() + delay_seconds
            if target > self._pause_until:
                self._pause_until = target

    async def await_cooldown(self) -> None:
        """Wait outside the concurrency semaphore if a shared 429 cooldown is active."""
        while True:
            async with self._lock:
                remaining = self._pause_until - self._clock()
            if remaining <= 0.0:
                return
            await self._sleep(remaining)

    async def acquire_token(self) -> None:
        """Wait until one request token is available in the RPM bucket."""
        while True:
            await self.await_cooldown()
            async with self._lock:
                now = self._clock()
                elapsed = max(0.0, now - self._last_refill)
                self._tokens = min(
                    self._capacity,
                    self._tokens + elapsed * self._refill_per_sec,
                )
                self._last_refill = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait_seconds = (1.0 - self._tokens) / self._refill_per_sec

            await self._sleep(wait_seconds)

    async def acquire_token_budget(self, tokens: int) -> None:
        """Reserve a conservative total-token estimate when a TPM cap is configured."""
        if self._tpm is None:
            return
        if tokens <= 0:
            raise ValueError("tokens must be positive")
        if tokens > self._tpm:
            raise ValueError(f"Request token estimate {tokens} exceeds configured TPM {self._tpm}")

        while True:
            await self.await_cooldown()
            async with self._lock:
                now = self._clock()
                elapsed = max(0.0, now - self._last_token_refill)
                assert self._available_token_budget is not None
                assert self._token_capacity is not None
                assert self._token_refill_per_sec is not None
                self._available_token_budget = min(
                    self._token_capacity,
                    self._available_token_budget + elapsed * self._token_refill_per_sec,
                )
                self._last_token_refill = now
                if self._available_token_budget >= tokens:
                    self._available_token_budget -= tokens
                    return
                wait_seconds = (tokens - self._available_token_budget) / self._token_refill_per_sec

            await self._sleep(wait_seconds)

    async def acquire_output_budget(self, output_tokens: int) -> None:
        """Reserve max_tokens against the OTPM bucket when an OTPM cap is configured."""
        if self._otpm is None:
            return
        if output_tokens <= 0:
            raise ValueError("output_tokens must be positive")
        if output_tokens > self._otpm:
            raise ValueError(
                f"Request max_tokens {output_tokens} exceeds configured OTPM {self._otpm}"
            )

        while True:
            await self.await_cooldown()
            async with self._lock:
                now = self._clock()
                elapsed = max(0.0, now - self._last_output_refill)
                assert self._available_output_budget is not None
                assert self._output_capacity is not None
                assert self._output_refill_per_sec is not None
                self._available_output_budget = min(
                    self._output_capacity,
                    self._available_output_budget + elapsed * self._output_refill_per_sec,
                )
                self._last_output_refill = now
                if self._available_output_budget >= output_tokens:
                    self._available_output_budget -= output_tokens
                    return
                wait_seconds = (
                    output_tokens - self._available_output_budget
                ) / self._output_refill_per_sec

            await self._sleep(wait_seconds)

    async def refund_token_budget(
        self,
        *,
        total_refund: int = 0,
        output_refund: int = 0,
    ) -> None:
        """Return unused reserved TPM/OTPM tokens after actual usage is known."""
        async with self._lock:
            if (
                self._tpm is not None
                and total_refund > 0
                and self._available_token_budget is not None
                and self._token_capacity is not None
            ):
                self._available_token_budget = min(
                    self._token_capacity,
                    self._available_token_budget + total_refund,
                )
            if (
                self._otpm is not None
                and output_refund > 0
                and self._available_output_budget is not None
                and self._output_capacity is not None
            ):
                self._available_output_budget = min(
                    self._output_capacity,
                    self._available_output_budget + output_refund,
                )

    @asynccontextmanager
    async def slot(
        self,
        *,
        estimated_tokens: int = 1,
        estimated_output_tokens: int = 1,
    ) -> AsyncIterator[None]:
        """Wait for cooldown and RPM/TPM/OTPM budgets, then hold concurrency permit for call."""
        await self.await_cooldown()
        await self.acquire_token()
        await self.acquire_token_budget(estimated_tokens)
        await self.acquire_output_budget(estimated_output_tokens)
        await self.await_cooldown()
        async with self._semaphore:
            yield
