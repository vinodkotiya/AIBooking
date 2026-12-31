"""Property test for booking cancellation.

Feature: multi-tenant-booking-mvp, Property 21: Booking cancellation
**Validates: Requirements 13.3, 13.5**
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.domain.slot_loader import slots_for
from app.routers.admin_bookings import router
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_provider, seed_service_v2, seed_tenant

TENANT_A = ObjectId()
TENANT_B = ObjectId()
LOCAL_DATE = date(2030, 1, 7)  # Monday
NOW = datetime(2029, 1, 1, tzinfo=timezone.utc)
DAY_START = datetime(2030, 1, 7, 9, 0, tzinfo=timezone.utc)  # tenant tz is UTC


WEEKLY = [{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)]


async def _seed_service(repos, tenant_id, buffer_minutes):
    pid = await seed_provider(
        repos, tenant_id, name="Pat", buffer_minutes=buffer_minutes, weekly_hours=WEEKLY
    )
    sid = await seed_service_v2(repos, tenant_id, pid, name="Consultation")
    return pid, sid


async def _seed_booking(repos, tenant_id, provider_id, service_id, start, duration, buffer_minutes, status):
    end = start + timedelta(minutes=duration)
    bid = await seed_booking(
        repos,
        tenant_id,
        service_id,
        provider_id,
        start,
        end,
        provider_id=provider_id,
        schema_version=2,
        status=status,
        buffer_end_datetime=end + timedelta(minutes=buffer_minutes),
        created_at=NOW,
    )
    return {"_id": bid, "tenant_id": tenant_id}

def _client(repos):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(
        TENANT_A, ObjectId(), "admin"
    )
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    status=st.sampled_from(["confirmed", "pending"]),
    slot_index=st.integers(min_value=0, max_value=20),
    duration=st.sampled_from([15, 30, 45, 60]),
    buffer_minutes=st.sampled_from([0, 15, 30]),
)
def test_property_21_booking_cancellation(status, slot_index, duration, buffer_minutes):
    """Feature: multi-tenant-booking-mvp, Property 21: Booking cancellation"""
    repos = make_repos()
    tenant_a = {"_id": TENANT_A, "tenant_id": TENANT_A, "name": "A", "timezone": "UTC"}
    start = DAY_START + timedelta(minutes=15 * slot_index)

    async def seed():
        await seed_tenant(repos, "a", "UTC", tenant_id=TENANT_A, name="A")
        await seed_tenant(repos, "b", "UTC", tenant_id=TENANT_B, name="B")
        pa, sa = await _seed_service(repos, TENANT_A, buffer_minutes)
        pb, sb = await _seed_service(repos, TENANT_B, buffer_minutes)
        live = await _seed_booking(repos, TENANT_A, pa, sa, start, duration, buffer_minutes, status)
        done = await _seed_booking(repos, TENANT_A, pa, sa, start, duration, buffer_minutes, "cancelled")
        foreign = await _seed_booking(repos, TENANT_B, pb, sb, start, duration, buffer_minutes, status)
        svc_a = await repos.scoped("services", TENANT_A, "provider").get(pa)
        return svc_a, live, done, foreign

    svc_a, live, done, foreign = asyncio.run(seed())
    client = _client(repos)

    def stored(doc):
        return asyncio.run(repos.scoped("bookings", doc["tenant_id"]).get(doc["_id"]))

    def slots():
        return asyncio.run(slots_for(repos, tenant_a, svc_a, LOCAL_DATE, duration, NOW))
    # The live booking occupies its time before cancellation.
    assert start not in slots()

    # Cancel a confirmed/pending booking (Req 13.3).
    resp = client.post(f"/api/admin/bookings/{live['_id']}/cancel")
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "cancelled"
    assert stored(live)["status"] == "cancelled"

    # Freed time reappears (Req 13.4).
    assert start in slots()

    # Cancelling again -> 409, nothing changes (Req 13.5).
    before = stored(live)
    assert client.post(f"/api/admin/bookings/{live['_id']}/cancel").status_code == 409
    assert stored(live) == before
    assert client.post(f"/api/admin/bookings/{done['_id']}/cancel").status_code == 409
    assert stored(done)["status"] == "cancelled"

    # Another tenant's booking -> 404, unchanged (Req 9.4).
    foreign_before = stored(foreign)
    resp = client.post(f"/api/admin/bookings/{foreign['_id']}/cancel")
    assert resp.status_code == 404
    assert stored(foreign) == foreign_before
    assert stored(foreign)["status"] == status
