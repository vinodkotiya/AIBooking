"""In-process sliding-window rate limiter keyed by client IP (Requirement 16.4).

The limiter class is isolated so it can be replaced by a shared-store
implementation if the App Service scales out.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Callable, Deque, Dict, Optional

from fastapi import Depends, HTTPException, Request

from app.auth.dependencies import get_current_identity
from app.auth.identity import Identity
from app.config import get_settings

DEFAULT_LIMIT = 10
DEFAULT_WINDOW_SECONDS = 60.0


def client_ip(request: Request) -> str:
    """First X-Forwarded-For hop, else the socket address."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class SlidingWindowRateLimiter:
    def __init__(
        self,
        limit: int = DEFAULT_LIMIT,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> Optional[int]:
        """Record a hit. Return None if allowed, else seconds to wait (>= 1)."""
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(1, math.ceil(hits[0] + self.window_seconds - now))
            hits.append(now)
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def make_rate_limit_dependency(limiter: SlidingWindowRateLimiter):
    """Build a FastAPI dependency that raises 429 with Retry-After."""

    async def dependency(request: Request) -> None:
        retry_after = limiter.check(client_ip(request))
        if retry_after is not None:
            raise HTTPException(
                status_code=429,
                detail="Too many requests",
                headers={"Retry-After": str(retry_after)},
            )

    return dependency


default_limiter = SlidingWindowRateLimiter()
rate_limit = make_rate_limit_dependency(default_limiter)


def make_identity_rate_limit_dependency(get_limiter: Callable[[], SlidingWindowRateLimiter]):
    """Build a FastAPI dependency that rate-limits per authenticated oid.

    Returns the Identity so routes do not authenticate twice.
    """

    async def dependency(identity: Identity = Depends(get_current_identity)) -> Identity:
        retry_after = get_limiter().check(identity.oid)
        if retry_after is not None:
            raise HTTPException(
                status_code=429,
                detail="Too many requests",
                headers={"Retry-After": str(max(1, retry_after))},
            )
        return identity

    return dependency


_onboarding_limiter: Optional[SlidingWindowRateLimiter] = None
_onboarding_lock = threading.Lock()


def get_onboarding_limiter() -> SlidingWindowRateLimiter:
    global _onboarding_limiter
    with _onboarding_lock:
        if _onboarding_limiter is None:
            s = get_settings()
            _onboarding_limiter = SlidingWindowRateLimiter(
                limit=s.onboarding_rate_limit,
                window_seconds=s.onboarding_rate_window_seconds,
            )
        return _onboarding_limiter


onboarding_rate_limit = make_identity_rate_limit_dependency(get_onboarding_limiter)