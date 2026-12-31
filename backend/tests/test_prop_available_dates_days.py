"""Property 3: Days bound validation.

Feature: booking-date-availability, Property 3: Days bound validation
**Validates: Requirements 1.5**
"""
from __future__ import annotations

import asyncio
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


class _ResetClient(TestClient):
    """TestClient that clears the rate limiter before every request."""

    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


def _setup():
    repos = make_repos()

    async def seed():
        tid = await seed_tenant(repos, "acme", tz="UTC")
        pid = await seed_provider(
            repos, tid, name="p", description="x", buffer_minutes=0, active=True,
            weekly_hours=[
                {"weekday": d, "start": "09:00", "end": "17:00"} for d in range(7)
            ],
        )
        return await seed_service(
            repos, tid, provider_id=pid, name="s", description="d", image_url=None,
            session_type="in_person", location="Room", meeting_link=None,
            booking_type="prepay", payment_url="https://pay.example/x", active=True,
            duration_prices=[{"duration_minutes": 30, "price": Decimal("10.00")}],
        )

    sid = asyncio.run(seed())
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    return _ResetClient(app), sid


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(days=st.integers(min_value=-100, max_value=200))
def test_property_3_days_bound_validation(days):
    """Feature: booking-date-availability, Property 3: Days bound validation"""
    c, sid = _setup()
    r = c.get(
        f"{BASE}/services/{sid}/available-dates",
        params={"duration": 30, "from": "2099-01-05", "days": days},
    )
    assert r.status_code == (200 if 1 <= days <= 60 else 422)
