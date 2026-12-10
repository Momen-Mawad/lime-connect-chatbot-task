from __future__ import annotations

import math
import threading
import time

from fastapi import HTTPException, Request, status

_MAX_TRACKED_CLIENTS = 10_000


class RateLimiter:
    """Thread-safe in-memory per-IP token-bucket rate limiter."""

    def __init__(self, requests_per_minute: float = 30.0, burst: int = 10) -> None:
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive.")
        if burst <= 0:
            raise ValueError("burst must be positive.")
        self.requests_per_minute = requests_per_minute
        self.burst = burst
        self._refill_rate = requests_per_minute / 60.0
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def _evict_stale_if_needed(self, now: float) -> None:
        if len(self._buckets) < _MAX_TRACKED_CLIENTS:
            return
        stale_cutoff = now - (self.burst / self._refill_rate) * 2.0
        stale_keys = [key for key, (_, ts) in self._buckets.items() if ts < stale_cutoff]
        for key in stale_keys:
            del self._buckets[key]
        if len(self._buckets) >= _MAX_TRACKED_CLIENTS:
            oldest_key = min(self._buckets, key=lambda key: self._buckets[key][1])
            del self._buckets[oldest_key]

    def allow(self, client_key: str) -> tuple[bool, int]:
        """Consume one token for client_key or return (False, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            self._evict_stale_if_needed(now)
            tokens, last_ts = self._buckets.get(client_key, (float(self.burst), now))
            elapsed = max(0.0, now - last_ts)
            tokens = min(float(self.burst), tokens + elapsed * self._refill_rate)
            if tokens >= 1.0:
                self._buckets[client_key] = (tokens - 1.0, now)
                return True, 0
            self._buckets[client_key] = (tokens, now)
            deficit = 1.0 - tokens
            retry_after = max(1, math.ceil(deficit / self._refill_rate))
            return False, retry_after


_DEFAULT_RATE_LIMITER = RateLimiter(requests_per_minute=30.0, burst=10)
_DEFAULT_AUTH_RATE_LIMITER = RateLimiter(requests_per_minute=10.0, burst=10)


def extract_client_ip(request: Request) -> str:
    """Resolve client IP from X-Real-IP (set by trusted proxy) or direct client host."""
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_rate_limit(request: Request, limiter: RateLimiter) -> None:
    allowed, retry_after = limiter.allow(extract_client_ip(request))
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please retry shortly.",
            headers={"Retry-After": str(retry_after)},
        )


def check_rate_limit(request: Request) -> None:
    """FastAPI dependency enforcing the per-IP token-bucket rate limit."""
    limiter_obj: object = getattr(request.app.state, "rate_limiter", None)
    limiter = limiter_obj if isinstance(limiter_obj, RateLimiter) else _DEFAULT_RATE_LIMITER
    _enforce_rate_limit(request, limiter)


def check_auth_rate_limit(request: Request) -> None:
    """FastAPI dependency enforcing a stricter (10 req/min) rate limit on auth verification."""
    limiter_obj: object = getattr(request.app.state, "auth_rate_limiter", None)
    limiter = limiter_obj if isinstance(limiter_obj, RateLimiter) else _DEFAULT_AUTH_RATE_LIMITER
    _enforce_rate_limit(request, limiter)
