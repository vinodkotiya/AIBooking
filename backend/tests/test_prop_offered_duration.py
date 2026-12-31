"""Property 12: Offered duration check.

Feature: provider-services-pricing, Property 12: Offered duration check
**Validates: Requirements 9.7, 10.3**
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
from tests.seed import seed_provider, seed_service_v2, seed_tenant

BASE = "/api/public/tenants/acme"
DATE = "2099-01-05"
ALL = [15, 30, 45, 60, 90, 120]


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


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    offered=st.lists(st.sampled_from(ALL), min_size=1, max_size=6, unique=True),
    requested=st.sampled_from(ALL),
)
def test_property_12_offered_duration_check(offered, requested):
    """Feature: provider-services-pricing, Property 12: Offered duration check"""
    repos = make_repos()

    async def seed():
        tid = await seed_tenant(repos, "acme", tz="UTC")
        pid = await seed_provider(
            repos, tid, name="p", buffer_minutes=0, active=True,
            weekly_hours=[
                {"weekday": d, "start": "09:00", "end": "17:00"} for d in range(7)
            ],
        )
        sid = await seed_service_v2(
            repos, tid, pid,
            duration_prices=[
                {"duration_minutes": d, "price": Decimal("0")} for d in offered
            ],
        )
        return pid, sid

    pid, sid = asyncio.run(seed())
    c = make_client(repos)

    r = c.get(
        f"{BASE}/services/{sid}/slots", params={"date": DATE, "duration": requested}
    )
    assert r.status_code == (200 if requested in offered else 422)

    if requested not in offered:
        r = c.post(
            f"{BASE}/bookings",
            json={
                "provider_id": str(pid),
                "service_id": str(sid),
                "start_datetime": f"{DATE}T10:00:00+00:00",
                "duration": requested,
                "customer_name": "Cust",
                "customer_email": "c@example.com",
                "customer_phone": "5551234",
            },
        )
        assert r.status_code == 422
