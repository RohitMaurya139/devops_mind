"""Thread-safe sliding-window rate limiter for Model Playground requests (P8.1)."""

from __future__ import annotations

import math
import threading
import time
from collections import deque

_lock = threading.Lock()
_buckets: dict[str, deque[float]] = {}
_WINDOW_SECONDS = 60.0


def check_rate_limit(
    key: str,
    *,
    limit_per_min: int,
    now: float | None = None,
) -> tuple[bool, int]:
    """Check and record one request against a 60-second sliding window.

    Returns ``(allowed, retry_after_seconds)``.
    """
    current = now if now is not None else time.monotonic()
    cutoff = current - _WINDOW_SECONDS

    with _lock:
        bucket = _buckets.get(key)
        if bucket is None:
            bucket = deque()
            _buckets[key] = bucket

        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= limit_per_min:
            oldest = bucket[0]
            retry_after = max(1, math.ceil((oldest + _WINDOW_SECONDS) - current))
            return False, retry_after

        bucket.append(current)
        return True, 0


def reset_rate_limits() -> None:
    """Clear all in-memory buckets (intended for automated tests)."""
    with _lock:
        _buckets.clear()
