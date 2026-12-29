"""Property test for the booking status filter (backend part).

Feature: multi-tenant-booking-mvp, Property 22: Booking status filter and row rendering
**Validates: Requirements 13.6**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_bookings import router
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_service, seed_tenant

TENANT_A = ObjectId()
TENANT_B = ObjectId()
BASE = datetime(2030, 1, 1, 9, 0, tzinfo=timezone.utc)
STATUSES = ["confirmed", "pending", "cancelled"]

booking_st = st.fixed_dictionaries(
    {
        "tenant": st.sampled_from(["A", "B"]),
        "status": st.sampled_from(STATUSES),
        "offset_min": st.integers(min_value=0, max_value=60 * 24 * 30),
    }
)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(bookings=st.lists(booking_st, min_size=0, max_size=12))
def test_property_22_status_filter(bookings):
    """Feature: multi-tenant-booking-mvp, Property 22: Booking status filter and row rendering"""
    repos = make_repos()
    tenants = {"A": TENANT_A, "B": TENANT_B}

    async def seed():
        await seed_tenant(repos, "a", "UTC", tenant_id=TENANT_A, name="A")
        await seed_tenant(repos, "b", "UTC", tenant_id=TENANT_B, name="B")
        svc = {
            "A": await seed_service(repos, TENANT_A, name="Svc"),
            "B": await seed_service(repos, TENANT_B, name="Svc"),
        }
        out = []
        for b in bookings:
            start = BASE + timedelta(minutes=b["offset_min"])
            bid = await seed_booking(
                repos,
                tenants[b["tenant"]],
                svc[b["tenant"]],
                svc[b["tenant"]],
                start,
                start + timedelta(minutes=30),
                status=b["status"],
            )
            out.append({"_id": bid, "tenant_id": tenants[b["tenant"]], "status": b["status"]})
        return out

    docs = asyncio.run(seed())
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT_A, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    client = TestClient(app)

    mine = [d for d in docs if d["tenant_id"] == TENANT_A]

    resp = client.get("/api/admin/bookings")
    assert resp.status_code == 200, resp.text
    assert {r["id"] for r in resp.json()["bookings"]} == {str(d["_id"]) for d in mine}

    for status in STATUSES:
        resp = client.get("/api/admin/bookings", params={"status": status})
        assert resp.status_code == 200, resp.text
        rows = resp.json()["bookings"]
        assert {r["id"] for r in rows} == {str(d["_id"]) for d in mine if d["status"] == status}
        assert len(rows) == len({r["id"] for r in rows})
        assert all(r["status"] == status for r in rows)


def test_invalid_status_returns_422():
    repos = make_repos()
    asyncio.run(seed_tenant(repos, "a", "UTC", tenant_id=TENANT_A, name="A"))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT_A, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    client = TestClient(app)
    for bad in ["bogus", "CONFIRMED", "done"]:
        assert client.get("/api/admin/bookings", params={"status": bad}).status_code == 422
