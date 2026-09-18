"""In-process request throttling.

The deployment runs a single uvicorn process (see `docs/deployment.md`), so a shared
counter would buy nothing but a Redis dependency. This limiter is deliberately local.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class RateLimitPolicy:
    limit: int
    window_seconds: int

    @property
    def enabled(self) -> bool:
        return self.limit > 0


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    remaining: int
    retry_after_seconds: int


class SlidingWindowLimiter:
    """A sliding-window log of attempt timestamps, keyed by an opaque string.

    A sliding window is used rather than a fixed one so that a client cannot double its
    budget by straddling a window boundary. A permitted check consumes one unit; a
    refused check consumes nothing.
    """

    def __init__(
        self,
        policy: RateLimitPolicy,
        *,
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.policy = policy
        self.max_keys = max(1, max_keys)
        self._clock = clock
        self._windows: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def tracked_keys(self) -> int:
        with self._lock:
            return len(self._windows)

    def check(self, key: str) -> RateLimitDecision:
        if not self.policy.enabled:
            return RateLimitDecision(allowed=True, remaining=0, retry_after_seconds=0)

        now = self._clock()
        with self._lock:
            window = self._windows.get(key)
            if window is None:
                window = deque()
                self._windows[key] = window
            else:
                self._windows.move_to_end(key)

            self._discard_expired(window, now)
            if len(window) >= self.policy.limit:
                return RateLimitDecision(False, 0, self._retry_after(window, now))

            window.append(now)
            self._forget_least_recently_used()
            return RateLimitDecision(True, self.policy.limit - len(window), 0)

    def _discard_expired(self, window: deque[float], now: float) -> None:
        while window and now - window[0] >= self.policy.window_seconds:
            window.popleft()

    def _retry_after(self, window: deque[float], now: float) -> int:
        oldest = window[0]
        remaining = self.policy.window_seconds - (now - oldest)
        # Never advertise zero: an immediate retry would still be refused.
        return max(1, math.ceil(remaining))

    def _forget_least_recently_used(self) -> None:
        while len(self._windows) > self.max_keys:
            self._windows.popitem(last=False)
