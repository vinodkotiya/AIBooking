"""Properties 6, 9, 10: booking creation with hidden prices and pay-later link.

**Validates: Requirements 3.6, 3.13, 4.6, 4.7, 4.8, 4.9**
"""
from __future__ import annotations

import asyncio
from decimal import Decimal

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from app.domain.schema import booking_outcome
from app.ratelimit import default_limiter
from app.routers.public import router
from app.tenancy.provisioning import create_tenant
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service_v2

BASE = "/api/public/tenants/acme"
DATE = "2099-01-05"

prices = st.decimals(
    min_value=Decimal("0.00"), max_value=Decimal("999.99"), places=2, allow_nan=False
)
links = st.from_regex(r"https://[a-z]{3,10}\.example/[a-z0-9]{1,10}", fullmatch=True)


class _ResetClient(TestClient):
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
    booking_type=st.sampled_from(["free", "prepay"]),
    hide_price=st.booleans(),
    price=prices,
    free_link=st.one_of(st.none(), links),
    prepay_link=links,
)
def test_booking_creation_properties(booking_type, hide_price, price, free_link, prepay_link):
    """Feature: logo-hideprice-paylink, Property 6: Booking snapshot keeps the real price
    Feature: logo-hideprice-paylink, Property 9: Booking outcome unchanged
    Feature: logo-hideprice-paylink, Property 10: pay_later_url presence
    """
    link = prepay_link if booking_type == "prepay" else free_link
    repos = make_repos()

    async def seed():
        tid = await create_tenant(
            repos,
            {"name": "acme", "tenant_slug": "acme", "timezone": "UTC", "currency": "CAD"},
        )
        pid = await seed_provider(
            repos, tid, name="p", buffer_minutes=0,
            weekly_hours=[{"weekday": d, "start": "09:00", "end": "17:00"} for d in range(7)],
        )
        sid = await seed_service_v2(
            repos, tid, pid, booking_type=booking_type, payment_url=link,
            duration_prices=[
                {"duration_minutes": 60, "price": price, "hide_price": hide_price}
            ],
        )
        return tid, pid, sid

    tid, pid, sid = asyncio.run(seed())
    c = make_client(repos)
    r = c.post(
        f"{BASE}/bookings",
        json={
            "provider_id": str(pid),
            "service_id": str(sid),
            "start_datetime": f"{DATE}T10:00:00+00:00",
            "duration": 60,
            "customer_name": "Cust",
            "customer_email": "c@example.com",
            "customer_phone": "5551234",
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()

    async def stored():
        return await repos.scoped("bookings", tid).get(ObjectId(body["id"]))

    # Property 6
    assert Decimal(str(asyncio.run(stored())["price"])) == price

    # Property 9
    status, pay = booking_outcome(booking_type, price, link)
    assert body["status"] == status
    assert body["payment_url"] == pay
    assert body["hide_price"] is hide_price

    # Property 10
    expected_later = link if booking_type == "free" and link else None
    assert body["pay_later_url"] == expected_later

    # Hidden price is nulled in the response
    if hide_price:
        assert body["price"] is None
    else:
        assert Decimal(body["price"]) == price
