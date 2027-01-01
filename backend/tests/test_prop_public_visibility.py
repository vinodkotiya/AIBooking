"""Property 16: Public visibility.

Feature: provider-services-pricing, Property 16: Public visibility
**Validates: Requirements 6.4, 6.5, 6.8, 7.1, 7.2, 7.3**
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
FORBIDDEN = {
    "buffer_minutes", "weekly_hours", "payment_url", "tenant_id", "schema_version",
}
PROVIDER_KEYS = {"id", "name", "image_url", "description", "availability", "booking_count"}
SERVICE_KEYS = {
    "id", "name", "description", "image_url", "session_type", "booking_type",
    "duration_prices",
}
SLOT_KEYS = {"timezone", "date", "duration", "slots"}
DATE = "2099-01-05"


def make_client(repos):
    default_limiter.reset()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    return _ResetClient(app)


class _ResetClient(TestClient):
    """TestClient that clears the rate limiter before every request."""

    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


def _booking_body(pid, sid):
    return {
        "provider_id": str(pid),
        "service_id": str(sid),
        "start_datetime": f"{DATE}T10:00:00+00:00",
        "duration": 30,
        "customer_name": "Cust",
        "customer_email": "c@example.com",
        "customer_phone": "5551234",
    }


async def _seed_service(repos, tid, pid, name, active):
    return await seed_service(
        repos, tid, provider_id=pid, name=name, description="d", image_url=None,
        session_type="in_person", location="Room", meeting_link=None,
        booking_type="prepay", payment_url="https://pay.example/x", active=active,
        duration_prices=[{"duration_minutes": 30, "price": Decimal("10.00")}],
    )


flags = st.lists(
    st.tuples(st.booleans(), st.lists(st.booleans(), max_size=3)), min_size=1, max_size=4
)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(spec=flags)
def test_property_16_public_visibility(spec):
    """Feature: provider-services-pricing, Property 16: Public visibility"""
    repos = make_repos()

    async def seed():
        tid = await seed_tenant(repos, "acme", tz="UTC")
        out = []
        for n, (pa, svc_flags) in enumerate(spec):
            pid = await seed_provider(
                repos, tid, name=f"p{n}", description="x", buffer_minutes=15, active=pa,
                weekly_hours=[
                    {"weekday": d, "start": "09:00", "end": "17:00"} for d in range(7)
                ],
            )
            ids = [
                (await _seed_service(repos, tid, pid, f"s{n}-{i}", a), a)
                for i, a in enumerate(svc_flags)
            ]
            out.append((pid, pa, ids))
        return out

    seeded = asyncio.run(seed())
    c = make_client(repos)

    # Provider list: active providers with >= 1 active service.
    r = c.get(f"{BASE}/providers")
    assert r.status_code == 200
    listed = r.json()
    assert {p["id"] for p in listed} == {
        str(pid) for pid, pa, ids in seeded if pa and any(a for _, a in ids)
    }
    for p in listed:
        assert set(p) == PROVIDER_KEYS

    tenant = c.get(BASE)
    assert tenant.status_code == 200
    assert not FORBIDDEN & set(tenant.json())

    for pid, pa, ids in seeded:
        # Provider services.
        r = c.get(f"{BASE}/providers/{pid}/services")
        if not pa:
            assert r.status_code == 404
        else:
            assert r.status_code == 200
            assert {s["id"] for s in r.json()} == {str(i) for i, a in ids if a}
            for s in r.json():
                assert set(s) == SERVICE_KEYS
                assert not FORBIDDEN & set(s)

        for sid, sa in ids:
            # Slots.
            r = c.get(
                f"{BASE}/services/{sid}/slots", params={"date": DATE, "duration": 30}
            )
            if pa and sa:
                assert r.status_code == 200
                assert set(r.json()) == SLOT_KEYS
                assert not FORBIDDEN & set(r.json())
            else:
                assert r.status_code == 404

            # Booking creation for inactive provider or service.
            if not (pa and sa):
                r = c.post(f"{BASE}/bookings", json=_booking_body(pid, sid))
                assert r.status_code == 404
