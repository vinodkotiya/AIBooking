"""Property 26: Rate limiting by client IP.

Feature: multi-tenant-booking-mvp, Property 26: Rate limiting by client IP

**Validates: Requirements 16.4**
"""
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.ratelimit import SlidingWindowRateLimiter, make_rate_limit_dependency

ips = st.ip_addresses(v=4).map(str)


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@settings(max_examples=100, deadline=None)
@given(
    limit=st.integers(min_value=1, max_value=15),
    extra=st.integers(min_value=1, max_value=10),
    ip_a=ips,
    ip_b=ips,
)
def test_limiter_rejects_beyond_limit_and_isolates_ips(limit, extra, ip_a, ip_b):
    """Feature: multi-tenant-booking-mvp, Property 26: Rate limiting by client IP"""
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(limit=limit, window_seconds=60.0, clock=clock)

    for _ in range(limit):
        assert limiter.check(ip_a) is None
        clock.t += 0.01
    for _ in range(extra):
        retry = limiter.check(ip_a)
        assert retry is not None and retry >= 1

    if ip_b != ip_a:
        assert limiter.check(ip_b) is None

    # After the window passes, the IP is allowed again.
    clock.t += 61
    assert limiter.check(ip_a) is None


@settings(max_examples=100, deadline=None)
@given(
    limit=st.integers(min_value=1, max_value=10),
    extra=st.integers(min_value=1, max_value=5),
    ip_a=ips,
    ip_b=ips,
)
def test_dependency_returns_429_with_retry_after(limit, extra, ip_a, ip_b):
    """Feature: multi-tenant-booking-mvp, Property 26: Rate limiting by client IP"""
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(limit=limit, window_seconds=60.0, clock=clock)
    app = FastAPI()

    @app.post("/book", dependencies=[Depends(make_rate_limit_dependency(limiter))])
    async def book():
        return {"ok": True}

    client = TestClient(app)
    headers_a = {"X-Forwarded-For": f"{ip_a}, 10.0.0.1"}

    for _ in range(limit):
        assert client.post("/book", headers=headers_a).status_code == 200
    for _ in range(extra):
        r = client.post("/book", headers=headers_a)
        assert r.status_code == 429
        assert int(r.headers["Retry-After"]) >= 1

    if ip_b != ip_a:
        r = client.post("/book", headers={"X-Forwarded-For": ip_b})
        assert r.status_code == 200
