"""Property 2: Currency change leaves snapshots unchanged.

Feature: provider-services-pricing, Property 2: Currency change leaves snapshots unchanged
**Validates: Requirements 1.5, 10.1**
"""
from __future__ import annotations

import asyncio
from decimal import Decimal

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.domain.currency import ISO_4217
from app.ratelimit import default_limiter
from app.routers.admin_tenant import router as tenant_router
from app.routers.public import router as public_router
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service, seed_tenant

BASE = "/api/public/tenants/acme"
DATE = "2099-01-05"
CODES = sorted(ISO_4217)


class _ResetClient(TestClient):
    """TestClient that clears the rate limiter before every request."""

    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


def _body(pid, sid, n):
    return {
        "provider_id": str(pid),
        "service_id": str(sid),
        "start_datetime": f"{DATE}T{9 + n:02d}:00:00+00:00",
        "duration": 30,
        "customer_name": "Cust",
        "customer_email": "c@example.com",
        "customer_phone": "5551234",
    }


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    first=st.sampled_from(CODES),
    changes=st.lists(st.sampled_from(CODES), min_size=1, max_size=3),
    n_before=st.integers(min_value=0, max_value=3),
)
def test_property_2_currency_change_leaves_snapshots_unchanged(first, changes, n_before):
    """Feature: provider-services-pricing, Property 2: Currency change leaves snapshots unchanged"""
    repos = make_repos()

    async def seed():
        tid = await seed_tenant(repos, "acme", tz="UTC")
        pid = await seed_provider(
            repos, tid, name="p", buffer_minutes=0,
            weekly_hours=[{"weekday": d, "start": "09:00", "end": "17:00"} for d in range(7)],
        )
        sid = await seed_service(
            repos, tid, provider_id=pid, name="s", booking_type="free", active=True,
            session_type="online", meeting_link="https://meet.example/x",
            duration_prices=[{"duration_minutes": 30, "price": Decimal("10.00")}],
        )
        return tid, pid, sid

    tid, pid, sid = asyncio.run(seed())

    app = FastAPI()
    app.include_router(public_router)
    app.include_router(tenant_router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tid, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    c = _ResetClient(app)

    async def stored():
        return {d["_id"]: d for d in await repos.scoped("bookings", tid).list()}

    slot = 0

    def book(expected_currency):
        nonlocal slot
        r = c.post(f"{BASE}/bookings", json=_body(pid, sid, slot))
        slot += 1
        assert r.status_code in (200, 201), r.text
        stored_doc = asyncio.run(stored())[ObjectId(r.json()["id"])]
        assert stored_doc["currency"] == expected_currency
        return stored_doc

    assert c.put("/api/admin/tenant", json={"currency": first}).status_code == 200
    for _ in range(n_before):
        book(first)

    current = first
    for new in changes:
        before = asyncio.run(stored())
        r = c.put("/api/admin/tenant", json={"currency": new})
        assert r.status_code == 200, r.text
        assert r.json()["currency"] == new
        after = asyncio.run(stored())
        assert {k: v["currency"] for k, v in after.items()} == {
            k: v["currency"] for k, v in before.items()
        }
        assert after == before
        current = new
        doc = book(current)
        assert doc["currency"] == new
