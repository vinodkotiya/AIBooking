"""In-process sliding-window rate limiter keyed by client IP (Requirement 16.4).

The limiter class is isolated so it can be replaced by a shared-store
implementation if the App Service scales out.
"""
from __future__ import annotations

import hashlib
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
        self._last_prune = float("-inf")

    def check(self, key: str) -> Optional[int]:
        """Record a hit. Return None if allowed, else seconds to wait (>= 1)."""
        now = self._clock()
        cutoff = now - self.window_seconds
        with self._lock:
            self._prune(now, cutoff)
            hits = self._hits.get(key)
            if hits is None:
                hits = deque()
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self.limit:
                if not hits:  # limit <= 0: nothing to wait for, never store empty
                    self._hits.pop(key, None)
                    return max(1, math.ceil(self.window_seconds))
                self._hits[key] = hits
                return max(1, math.ceil(hits[0] + self.window_seconds - now))
            hits.append(now)
            self._hits[key] = hits
            return None

    def _prune(self, now: float, cutoff: float) -> None:
        """Drop expired hits and empty deques once per window (bounds the map)."""
        if now - self._last_prune < self.window_seconds:
            return
        self._last_prune = now
        for k in list(self._hits):
            dq = self._hits[k]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if not dq:
                del self._hits[k]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._last_prune = float("-inf")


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


# --- Manage-booking limiters -------------------------------------------------

MANAGE_LIMIT = 60
MANAGE_WINDOW_SECONDS = 60.0
MANAGE_LINKS_IP_LIMIT = 10
MANAGE_LINKS_EMAIL_LIMIT = 3
MANAGE_LINKS_WINDOW_SECONDS = 900.0

manage_limiter = SlidingWindowRateLimiter(MANAGE_LIMIT, MANAGE_WINDOW_SECONDS)
manage_rate_limit = make_rate_limit_dependency(manage_limiter)

_manage_links_ip_limiter = SlidingWindowRateLimiter(
    MANAGE_LINKS_IP_LIMIT, MANAGE_LINKS_WINDOW_SECONDS
)
_manage_links_email_limiter = SlidingWindowRateLimiter(
    MANAGE_LINKS_EMAIL_LIMIT, MANAGE_LINKS_WINDOW_SECONDS
)


def get_manage_links_ip_limiter() -> SlidingWindowRateLimiter:
    return _manage_links_ip_limiter


def get_manage_links_email_limiter() -> SlidingWindowRateLimiter:
    return _manage_links_email_limiter


def manage_links_email_key(slug: str, email: str) -> str:
    """Limiter key for one tenant and email; the address itself is never stored."""
    return hashlib.sha256(f"{slug}:{email.lower()}".encode("utf-8")).hexdigest()


def reset_manage_limiters() -> None:
    """Clear all manage limiters (tests)."""
    manage_limiter.reset()
    _manage_links_ip_limiter.reset()
    _manage_links_email_limiter.reset()