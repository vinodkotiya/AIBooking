"""Property test: the admin list reflects confirmations.

Feature: admin-confirm-booking, Property 6: List reflects the new status
**Validates: Requirements 5.1, 5.2**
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
from tests.seed import seed_provider, seed_service_v2, seed_tenant

TENANT = ObjectId()
ADMIN_ID = ObjectId()
NOW = datetime(2029, 1, 1, tzinfo=timezone.utc)
START = datetime(2030, 1, 7, 9, 0, tzinfo=timezone.utc)
DURATION = 30
WEEKLY = [{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)]

# Each booking: (initial status, whether the admin confirms it if pending)
booking_st = st.tuples(
    st.sampled_from(["pending", "confirmed", "cancelled"]), st.booleans()
)


async def _seed(repos, statuses):
    await seed_tenant(repos, "a", "UTC", tenant_id=TENANT, name="A")
    pid = await seed_provider(repos, TENANT, name="Pat", buffer_minutes=0, weekly_hours=WEEKLY)
    sid = await seed_service_v2(repos, TENANT, pid, name="Consultation")
    ids = []
    for i, status in enumerate(statuses):
        start = START + timedelta(minutes=DURATION * i)
        end = start + timedelta(minutes=DURATION)
        doc = {
            "_id": ObjectId(),
            "service_id": sid,
            "provider_id": pid,
            "resource_id": pid,
            "schema_version": 2,
            "customer_name": f"Cust{i}",
            "customer_email": "c@example.com",
            "start_datetime": start,
            "end_datetime": end,
            "buffer_end_datetime": end,
            "duration_minutes": DURATION,
            "status": status,
            "created_at": NOW,
        }
        created = await repos.booking_service.create_booking(TENANT, pid, doc, start, end, NOW)
        ids.append(str(created["_id"]))
    return ids


def _statuses(client, params=None):
    resp = client.get("/api/admin/bookings", params=params)
    assert resp.status_code == 200, resp.text
    return {b["id"]: b["status"] for b in resp.json()["bookings"]}


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.lists(booking_st, min_size=1, max_size=6))
def test_list_reflects_confirmed_status(items):
    """Feature: admin-confirm-booking, Property 6: List reflects the new status"""
    repos = make_repos()
    ids = asyncio.run(_seed(repos, [s for s, _ in items]))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT, ADMIN_ID, "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    client = TestClient(app)

    expected = {bid: status for bid, (status, _) in zip(ids, items)}
    confirmed_now = set()
    for bid, (status, do_confirm) in zip(ids, items):
        if status == "pending" and do_confirm:
            resp = client.post(f"/api/admin/bookings/{bid}/confirm")
            assert resp.status_code == 200, resp.text
            expected[bid] = "confirmed"
            confirmed_now.add(bid)

    # Unfiltered list: exactly the confirmed subset changed, others unchanged.
    assert _statuses(client) == expected

    # Status filters agree with the expected statuses.
    for status in ("pending", "confirmed", "cancelled"):
        want = {b: s for b, s in expected.items() if s == status}
        assert _statuses(client, {"status": status}) == want
    assert confirmed_now <= set(_statuses(client, {"status": "confirmed"}))
    assert not confirmed_now & set(_statuses(client, {"status": "pending"}))
