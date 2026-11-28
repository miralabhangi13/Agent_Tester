"""Rate limiting and retry backoff: how we stay inside free-tier API limits."""

import asyncio
import random
import time
from collections import deque


class RateLimiter:
    """Allows at most `max_calls` calls in any rolling window of `period_s` seconds.

    "Sliding window log": we remember when each recent call started. If the window is
    full, we sleep until the oldest call drops out of it.
    """

    def __init__(self, max_calls: int, period_s: float = 60.0) -> None:
        if max_calls < 1:
            raise ValueError("max_calls must be at least 1")
        if period_s <= 0:
            raise ValueError("period_s must be greater than 0")
        self.max_calls = max_calls
        self.period_s = period_s
        self._call_times: deque[float] = deque()
        self._lock = asyncio.Lock()  # so waiting callers take turns instead of racing

    async def acquire(self) -> None:
        """Wait until another call is allowed, then record it."""
        async with self._lock:
            while True:
                now = time.monotonic()
                while self._call_times and now - self._call_times[0] >= self.period_s:
                    self._call_times.popleft()
                if len(self._call_times) < self.max_calls:
                    self._call_times.append(now)
                    return
                # Sleep until the oldest call leaves the window, then check again.
                await asyncio.sleep(self.period_s - (now - self._call_times[0]))


def backoff_delay(
    attempt: int,
    *,
    base_s: float,
    cap_s: float,
    retry_after_s: float | None = None,
    rng: random.Random | None = None,
) -> float:
    """How long to wait before retry number `attempt` (0 = the first retry).

    Exponential backoff with "full jitter": a random wait between 0 and
    min(cap, base * 2^attempt). The randomness spreads retries out, so many clients that
    failed at the same moment don't all retry at the same moment again.
    If the server sent Retry-After, we follow it (still capped).
    """
    if retry_after_s is not None:
        return min(cap_s, retry_after_s)
    ceiling = min(cap_s, base_s * (2**attempt))
    return (rng or random).uniform(0.0, ceiling)
