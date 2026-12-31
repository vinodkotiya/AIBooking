"""Property test: booking status follows booking type.

Feature: multi-tenant-booking-mvp, Property 11: Booking status follows booking type
**Validates: Requirements 7.1, 7.2**
"""
from __future__ import annotations

import asyncio

from bson import ObjectId
from hypothesis import HealthCheck, given, settings, strategies as st

from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service_v2, seed_tenant

SLUG = "acme"
DATE = "2035-06-12"

service_st = st.fixed_dictionaries(
    {
        "booking_type": st.sampled_from(["free", "prepay"]),
        "session_type": st.sampled_from(["in_person", "online"]),
        "duration": st.sampled_from([15, 30, 45, 60]),
        "buffer": st.integers(min_value=0, max_value=30),
        "price": st.sampled_from(["5", "20.50", "100"]),
        "pay_path": st.text(alphabet="abcdefghij0123456789", min_size=1, max_size=12),
        "hour": st.integers(min_value=9, max_value=15),
    }
)



def make_client(repos):
    """TestClient on a bare app with only the public router (app.main is migrated separately)."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db import get_repos
    from app.ratelimit import default_limiter
    from app.routers.public import router

    default_limiter.reset()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(p=service_st)
def test_property_11_booking_status_follows_booking_type(p):
    """Feature: multi-tenant-booking-mvp, Property 11: Booking status follows booking type"""
    from decimal import Decimal

    repos = make_repos()
    prepay = p["booking_type"] == "prepay"
    payment_url = f"https://pay.example.com/{p['pay_path']}" if prepay else None

    async def seed():
        tid = await seed_tenant(repos, SLUG)
        pid = await seed_provider(
            repos, tid, name="Pat", buffer_minutes=p["buffer"],
            weekly_hours=[
                {"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)
            ],
        )
        sid = await seed_service_v2(
            repos,
            tid,
            pid,
            name="Svc",
            description="d",
            duration_prices=[
                {"duration_minutes": d, "price": Decimal(p["price"])} for d in (15, 30, 45, 60)
            ],
            booking_type=p["booking_type"],
            session_type=p["session_type"],
            meeting_link="https://meet.example.com/x" if p["session_type"] == "online" else None,
            location="Room 1" if p["session_type"] == "in_person" else None,
            payment_url=payment_url,
        )
        return pid, sid, tid

    provider_id, service_id, tenant_id = asyncio.run(seed())
    client = make_client(repos)

    resp = client.post(
        f"/api/public/tenants/{SLUG}/bookings",
        json={
            "provider_id": str(provider_id),
            "service_id": str(service_id),
            "start_datetime": f"{DATE}T{p['hour']:02d}:00:00+00:00",
            "duration": p["duration"],
            "customer_name": "Jane Doe",
            "customer_email": "jane@example.com",
            "customer_phone": "555-0100",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    stored = asyncio.run(
        repos.scoped("bookings", tenant_id).get(ObjectId(body["id"]))
    )
    assert stored is not None

    if prepay:
        assert body["status"] == "pending"
        assert body["payment_url"] == payment_url
        assert stored["status"] == "pending"
        assert stored["payment_url"] == payment_url
    else:
        assert body["status"] == "confirmed"
        assert body["payment_url"] is None
        assert stored["status"] == "confirmed"
        assert stored["payment_url"] is None
