"""Property test for service deactivation.

Feature: multi-tenant-booking-mvp, Property 17: Deactivation retains bookings
**Validates: Requirements 10.10**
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
from app.routers.admin_services import router
from app.tenancy.repository import Cond
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_service

TENANT_A = ObjectId()
TENANT_B = ObjectId()
BASE = datetime(2030, 1, 1, 9, 0, tzinfo=timezone.utc)

booking_st = st.fixed_dictionaries(
    {
        "status": st.sampled_from(["confirmed", "pending", "cancelled"]),
        "offset_min": st.integers(min_value=0, max_value=60 * 24 * 30),
        "duration": st.sampled_from([15, 30, 45, 60]),
        "name": st.text(min_size=1, max_size=20).filter(lambda s: s.strip()),
    }
)


async def _seed_booking(repos, tenant_id, service_id, b):
    start = BASE + timedelta(minutes=b["offset_min"])
    end = start + timedelta(minutes=b["duration"])
    await seed_booking(
        repos,
        tenant_id,
        service_id,
        service_id,
        start,
        end,
        status=b["status"],
        customer_name=b["name"],
    )


async def _bookings(repos, service_id):
    docs = await repos.scoped("bookings", TENANT_A).list([Cond("service_id", "=", service_id)])
    return sorted(docs, key=lambda d: d["_id"])


async def _public_listing(repos, tenant_id):
    # Public listing semantics: tenant-scoped, kind service, active only.
    return await repos.scoped("services", tenant_id, "service").list([Cond("active", "=", True)])


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    bookings=st.lists(booking_st, min_size=0, max_size=8),
    other_bookings=st.lists(booking_st, min_size=0, max_size=3),
)
def test_property_17_deactivation_retains_bookings(bookings, other_bookings):
    """Feature: multi-tenant-booking-mvp, Property 17: Deactivation retains bookings"""
    repos = make_repos()

    async def seed():
        target = await seed_service(repos, TENANT_A)
        sibling = await seed_service(repos, TENANT_A)
        foreign = await seed_service(repos, TENANT_B)
        for b in bookings:
            await _seed_booking(repos, TENANT_A, target, b)
        for b in other_bookings:
            await _seed_booking(repos, TENANT_A, sibling, b)
        return target, sibling, foreign

    sid, sibling_id, foreign_id = asyncio.run(seed())

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT_A, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    client = TestClient(app)

    before = asyncio.run(_bookings(repos, sid))
    before_other = asyncio.run(_bookings(repos, sibling_id))
    assert sid in {d["_id"] for d in asyncio.run(_public_listing(repos, TENANT_A))}

    resp = client.post(f"/api/admin/services/{sid}/deactivate")
    assert resp.status_code == 200, resp.text
    assert resp.json()["active"] is False

    stored = asyncio.run(repos.scoped("services", TENANT_A, "service").get(sid))
    assert stored["active"] is False

    # Removed from public listing; other services remain.
    listed = {d["_id"] for d in asyncio.run(_public_listing(repos, TENANT_A))}
    assert sid not in listed
    assert sibling_id in listed
    assert foreign_id not in listed  # tenant B never appears in A's listing

    # Bookings: count and content unchanged.
    after = asyncio.run(_bookings(repos, sid))
    assert len(after) == len(before) == len(bookings)
    assert after == before
    assert asyncio.run(_bookings(repos, sibling_id)) == before_other

    # Other services untouched.
    assert asyncio.run(repos.scoped("services", TENANT_A, "service").get(sibling_id))["active"] is True
    assert asyncio.run(repos.scoped("services", TENANT_B, "service").get(foreign_id))["active"] is True
