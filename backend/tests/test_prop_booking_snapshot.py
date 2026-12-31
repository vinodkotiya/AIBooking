"""Property 13: Booking snapshot comes from the service.

Feature: provider-services-pricing, Property 13: Booking snapshot comes from the service
**Validates: Requirements 10.1, 10.2, 10.7**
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
from app.tenancy.provisioning import create_tenant
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service_v2

BASE = "/api/public/tenants/acme"
DATE = "2099-01-05"
DURATIONS = (15, 30, 45, 60)

prices = st.decimals(
    min_value=Decimal("1.00"), max_value=Decimal("999.99"), places=2, allow_nan=False
)
extra_values = st.one_of(
    st.integers(), st.text(max_size=8), st.decimals(allow_nan=False, allow_infinity=False).map(str)
)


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
    dprices=st.lists(prices, min_size=4, max_size=4),
    duration=st.sampled_from(DURATIONS),
    currency=st.sampled_from(["CAD", "USD", "EUR", "GBP"]),
    new_prices=st.lists(prices, min_size=4, max_size=4),
    extras=st.fixed_dictionaries(
        {}, optional={
            "price": extra_values, "currency": extra_values,
            "amount": extra_values, "duration_minutes": extra_values,
        },
    ),
)
def test_property_13_booking_snapshot(dprices, duration, currency, new_prices, extras):
    """Feature: provider-services-pricing, Property 13: Booking snapshot comes from the service"""
    repos = make_repos()
    dp = [
        {"duration_minutes": d, "price": p} for d, p in zip(DURATIONS, dprices)
    ]

    async def seed():
        tid = await create_tenant(
            repos,
            {"name": "acme", "tenant_slug": "acme", "timezone": "UTC", "currency": currency},
        )
        pid = await seed_provider(
            repos, tid, name="p", buffer_minutes=0,
            weekly_hours=[{"weekday": d, "start": "09:00", "end": "17:00"} for d in range(7)],
        )
        sid = await seed_service_v2(
            repos, tid, pid, booking_type="prepay",
            payment_url="https://pay.example/x", duration_prices=dp,
        )
        return tid, pid, sid

    tid, pid, sid = asyncio.run(seed())
    c = make_client(repos)
    body = {
        "provider_id": str(pid),
        "service_id": str(sid),
        "start_datetime": f"{DATE}T10:00:00+00:00",
        "duration": duration,
        "customer_name": "Cust",
        "customer_email": "c@example.com",
        "customer_phone": "5551234",
        **extras,
    }
    r = c.post(f"{BASE}/bookings", json=body)
    assert r.status_code == 201, r.text
    bid = r.json()["id"]

    from bson import ObjectId

    async def stored():
        return await repos.scoped("bookings", tid).get(ObjectId(bid))

    expected = dprices[DURATIONS.index(duration)]
    b = asyncio.run(stored())
    assert b["provider_id"] == pid
    assert b["service_id"] == sid
    assert b["duration_minutes"] == duration
    assert Decimal(str(b["price"])) == expected
    assert b["currency"] == currency
    before = dict(b)

    async def edit():
        await repos.scoped("services", tid, "service").update(
            sid,
            {"duration_prices": [
                {"duration_minutes": d, "price": p} for d, p in zip(DURATIONS, new_prices)
            ]},
        )

    asyncio.run(edit())
    assert asyncio.run(stored()) == before
