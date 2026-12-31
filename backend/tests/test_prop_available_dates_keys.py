"""Property 4: Response exposes only allowed keys.

Feature: booking-date-availability, Property 4: Response exposes only allowed keys
**Validates: Requirements 1.9**
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import date, timedelta
from decimal import Decimal

from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from app.ratelimit import default_limiter
from app.routers.public import router
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service, seed_tenant

BASE = "/api/public/tenants/acme"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FORBIDDEN = ("weekly_hours", "buffer", "tenant_id")


class _ResetClient(TestClient):
    """TestClient that clears the rate limiter before every request."""

    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


def make_client(repos):
    default_limiter.reset()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    return _ResetClient(app)


hours = st.lists(
    st.tuples(
        st.integers(0, 6),
        st.integers(0, 20),
        st.integers(1, 3),
    ),
    max_size=7,
)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    weekly=hours,
    buffer=st.sampled_from([0, 5, 15, 30]),
    days=st.integers(1, 60),
    start_offset=st.integers(0, 30),
    use_from=st.booleans(),
)
def test_property_4_response_exposes_only_allowed_keys(
    weekly, buffer, days, start_offset, use_from
):
    """Feature: booking-date-availability, Property 4: Response exposes only allowed keys"""
    repos = make_repos()
    weekly_hours = [
        {"weekday": wd, "start": f"{h:02d}:00", "end": f"{h + n:02d}:00"}
        for wd, h, n in weekly
    ]

    async def seed():
        tid = await seed_tenant(repos, "acme", tz="UTC")
        pid = await seed_provider(
            repos, tid, name="p", description="x", buffer_minutes=buffer,
            active=True, weekly_hours=weekly_hours,
        )
        sid = await seed_service(
            repos, tid, provider_id=pid, name="s", description="d", image_url=None,
            session_type="in_person", location="Room", meeting_link=None,
            booking_type="prepay", payment_url="https://pay.example/x", active=True,
            duration_prices=[{"duration_minutes": 30, "price": Decimal("10.00")}],
        )
        return sid

    sid = asyncio.run(seed())
    c = make_client(repos)
    params = {"duration": 30, "days": days}
    if use_from:
        params["from"] = (date(2099, 1, 5) + timedelta(days=start_offset)).isoformat()
    r = c.get(f"{BASE}/services/{sid}/available-dates", params=params)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"timezone", "dates"}
    assert isinstance(body["dates"], list)
    for d in body["dates"]:
        assert isinstance(d, str) and DATE_RE.match(d)
    text = json.dumps(body)
    for word in FORBIDDEN:
        assert word not in text
