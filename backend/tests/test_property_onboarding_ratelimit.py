"""Property test for the per-oid rate limiter.

Feature: self-service-signin, Property 10: Rate limiter bounds requests per oid
**Validates: Requirements 10.1, 10.2, 10.3**
"""
from __future__ import annotations

from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.auth.dependencies import get_current_identity
from app.auth.identity import Identity
from app.config import get_settings
from app.ratelimit import (
    SlidingWindowRateLimiter,
    get_onboarding_limiter,
    make_identity_rate_limit_dependency,
)


def _build(limit: int, window: int):
    now = [0.0]
    limiter = SlidingWindowRateLimiter(limit=limit, window_seconds=window, clock=lambda: now[0])
    dep = make_identity_rate_limit_dependency(lambda: limiter)
    app = FastAPI()

    def fake_identity(request: Request) -> Identity:
        return Identity(oid=request.headers["x-oid"], email="u@example.com")

    app.dependency_overrides[get_current_identity] = fake_identity

    @app.post("/x")
    async def route(identity: Identity = Depends(dep)):
        return {"oid": identity.oid}

    return TestClient(app), now


@settings(max_examples=100, deadline=None)
@given(
    limit=st.integers(min_value=1, max_value=8),
    window=st.integers(min_value=1, max_value=30),
    events=st.lists(
        st.tuples(st.sampled_from(["a", "b", "c"]), st.integers(min_value=0, max_value=10)),
        min_size=1,
        max_size=40,
    ),
)
def test_rate_limiter_bounds_requests_per_oid(limit, window, events):
    """Feature: self-service-signin, Property 10: Rate limiter bounds requests per oid"""
    client, now = _build(limit, window)
    t = 0
    accepted: dict[str, list[int]] = {}
    for oid, dt in events:
        t += dt
        now[0] = float(t)
        # Reference model: allowed iff fewer than `limit` accepted hits in (t-window, t].
        recent = [x for x in accepted.get(oid, []) if x > t - window]
        expect_ok = len(recent) < limit

        r = client.post("/x", headers={"x-oid": oid})
        if expect_ok:
            assert r.status_code == 200, (oid, t, r.status_code)
            accepted.setdefault(oid, []).append(t)
        else:
            assert r.status_code == 429, (oid, t, r.status_code)
            assert int(r.headers["Retry-After"]) >= 1

    # Never more than `limit` accepted in any window, for every oid.
    for hits in accepted.values():
        for i, h in enumerate(hits):
            assert len([x for x in hits if h - window < x <= h]) <= limit


def test_other_oids_unaffected_by_exhausted_oid():
    client, now = _build(2, 60)
    for _ in range(2):
        assert client.post("/x", headers={"x-oid": "a"}).status_code == 200
    r = client.post("/x", headers={"x-oid": "a"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    assert client.post("/x", headers={"x-oid": "b"}).status_code == 200


def test_default_onboarding_limiter_uses_settings():
    s = get_settings()
    limiter = get_onboarding_limiter()
    assert limiter.limit == s.onboarding_rate_limit == 5
    assert limiter.window_seconds == s.onboarding_rate_window_seconds == 60
