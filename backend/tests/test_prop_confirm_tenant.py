"""Feature: admin-confirm-booking, Property 3: Tenant isolation.

**Validates: Requirements 2.2**
"""
from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

import app.repo.booking_service as bs
from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_bookings import router
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_provider, seed_service, seed_tenant

START = datetime(2030, 1, 7, 9, 0, tzinfo=timezone.utc)


async def _seed_tenant_booking(repos, tenant, slug, status, offset_min, duration):
    await seed_tenant(repos, slug, "UTC", tenant_id=tenant, name=slug.upper())
    p = await seed_provider(repos, tenant, name="Ann")
    s = await seed_service(repos, tenant, provider_id=p)
    start = START + timedelta(minutes=offset_min)
    return await seed_booking(repos, tenant, s, p, start, start + timedelta(minutes=duration),
                              provider_id=p, status=status)


def _client(repos, tenant):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tenant, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


def _raw(repos, tenant, b):
    return asyncio.run(repos.bookings.read_item(str(b), str(tenant)))


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    status_a=st.sampled_from(["pending", "confirmed", "cancelled"]),
    status_b=st.sampled_from(["pending", "confirmed", "cancelled"]),
    offset_a=st.integers(min_value=0, max_value=60 * 24 * 30),
    offset_b=st.integers(min_value=0, max_value=60 * 24 * 30),
    duration=st.sampled_from([15, 30, 45, 60]),
)
def test_cross_tenant_confirm_is_404_and_isolated(status_a, status_b, offset_a, offset_b, duration):
    repos = make_repos()
    ta, tb = ObjectId(), ObjectId()

    async def seed():
        a = await _seed_tenant_booking(repos, ta, "a", status_a, offset_a, duration)
        b = await _seed_tenant_booking(repos, tb, "b", status_b, offset_b, duration)
        return a, b

    ba, bb = asyncio.run(seed())
    before_a = copy.deepcopy(_raw(repos, ta, ba))
    before_b = copy.deepcopy(_raw(repos, tb, bb))

    calls = []
    orig = bs.on_booking_confirmed
    bs.on_booking_confirmed = lambda x: calls.append(x)
    try:
        # Admin of A targets B's booking: 404, nothing changes, no hook.
        resp = _client(repos, ta).post(f"/api/admin/bookings/{bb}/confirm")
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Booking not found"
        assert _raw(repos, tb, bb) == before_b
        assert _raw(repos, ta, ba) == before_a
        assert calls == []

        # Admin of A confirming A's own booking never alters B's booking.
        _client(repos, ta).post(f"/api/admin/bookings/{ba}/confirm")
        assert _raw(repos, tb, bb) == before_b
    finally:
        bs.on_booking_confirmed = orig
