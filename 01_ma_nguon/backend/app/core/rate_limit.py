"""Multi-worker rate limiter (PostgreSQL UNLOGGED bucket + memory-safe in-process sliding window)."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import AppException


class SlidingWindowRateLimiter:
    """Memory-safe in-process sliding-window rate limiter with automatic stale key eviction."""

    def __init__(self, window_seconds: int = 60, max_keys: int = 10_000) -> None:
        self._window = window_seconds
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._last_gc = time.monotonic()

    def _evict_expired(self, now: float) -> None:
        cutoff = now - self._window
        stale_keys = [k for k, dq in self._hits.items() if not dq or dq[-1] < cutoff]
        for k in stale_keys:
            self._hits.pop(k, None)
        self._last_gc = now

    def check(self, key: str, max_requests: int) -> None:
        """Record an attempt and raise HTTP 429 if the window limit is exceeded."""
        if max_requests <= 0:
            return
        now = time.monotonic()
        if len(self._hits) > self._max_keys or (now - self._last_gc) > self._window:
            self._evict_expired(now)

        cutoff = now - self._window
        bucket = self._hits[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            raise AppException(
                message="Quá nhiều yêu cầu trong thời gian ngắn. Vui lòng thử lại sau 1 phút.",
                status_code=429,
                code="RATE_LIMIT_EXCEEDED",
                details=[{"issue": f"Limit {max_requests} requests per {self._window}s exceeded"}],
            )
        bucket.append(now)

    def reset(self) -> None:
        """Clear recorded windows (for test isolation)."""
        self._hits.clear()


async def check_distributed_rate_limit(
    session: AsyncSession,
    *,
    scope: str,
    client_key: str,
    max_requests: int,
    window_seconds: int = 60,
) -> None:
    """Enforce shared multi-worker rate limit via PostgreSQL UNLOGGED table `rate_limit_buckets`.

    Uses a single atomic INSERT ... ON CONFLICT DO UPDATE so multiple Uvicorn workers
    enforce a unified rate limit without requiring Redis.
    """
    if max_requests <= 0:
        return
    bucket_key = f"{scope}:{client_key}"[:160]
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=window_seconds)

    # Atomic fixed-window counter reset when window expired, else increment
    hit_count = await session.scalar(
        text(
            """
            INSERT INTO rate_limit_buckets (bucket_key, window_start, hit_count)
            VALUES (:bucket_key, :now, 1)
            ON CONFLICT (bucket_key) DO UPDATE SET
                window_start = CASE
                    WHEN rate_limit_buckets.window_start < :cutoff THEN :now
                    ELSE rate_limit_buckets.window_start
                END,
                hit_count = CASE
                    WHEN rate_limit_buckets.window_start < :cutoff THEN 1
                    ELSE rate_limit_buckets.hit_count + 1
                END
            RETURNING hit_count
            """
        ),
        {"bucket_key": bucket_key, "now": now, "cutoff": cutoff},
    )
    # Persist bucket increment immediately so failed auth attempts cannot evade limits via rollback
    await session.commit()
    if int(hit_count or 0) > max_requests:
        raise AppException(
            message="Quá nhiều yêu cầu trong thời gian ngắn. Vui lòng thử lại sau 1 phút.",
            status_code=429,
            code="RATE_LIMIT_EXCEEDED",
            details=[{"issue": f"Limit {max_requests} requests per {window_seconds}s exceeded"}],
        )


login_rate_limiter = SlidingWindowRateLimiter(window_seconds=60)
login_account_rate_limiter = SlidingWindowRateLimiter(window_seconds=60)
forgot_password_rate_limiter = SlidingWindowRateLimiter(window_seconds=60)
forgot_password_email_rate_limiter = SlidingWindowRateLimiter(window_seconds=300)
reset_password_rate_limiter = SlidingWindowRateLimiter(window_seconds=60)


def reset_all_rate_limiters() -> None:
    """Clear all in-process sliding-window rate limiters (for test isolation)."""
    login_rate_limiter.reset()
    login_account_rate_limiter.reset()
    forgot_password_rate_limiter.reset()
    forgot_password_email_rate_limiter.reset()
    reset_password_rate_limiter.reset()
