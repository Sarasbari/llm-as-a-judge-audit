"""Async concurrency semaphore and token-bucket rate limiter."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import asynccontextmanager


class AsyncRateLimiter:
    """Combines max in-flight concurrency with token-bucket RPM throttling."""

    def __init__(
        self,
        *,
        max_concurrency: int = 4,
        rpm: int = 30,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if max_concurrency <= 0:
            raise ValueError("max_concurrency must be positive")
        if rpm <= 0:
            raise ValueError("rpm must be positive")

        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._rpm = rpm
        self._refill_per_sec = rpm / 60.0
        self._capacity = float(min(rpm, max_concurrency))
        self._tokens = self._capacity
        self._clock = clock_fn
        self._sleep = sleep_fn
        self._last_refill = self._clock()
        self._lock = asyncio.Lock()

    async def acquire_token(self) -> None:
        """Wait until one request token is available in the bucket."""
        while True:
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

    @asynccontextmanager
    async def slot(self) -> Iterator[None]:
        """Acquire both a concurrency slot and a rate-limit token."""
        async with self._semaphore:
            await self.acquire_token()
            yield

