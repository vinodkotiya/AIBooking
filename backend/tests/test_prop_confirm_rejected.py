"""Feature: admin-confirm-booking, Property 2: Rejected confirmations leave the booking unchanged.

**Validates: Requirements 2.1, 2.3, 2.4, 2.6**
"""
from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timedelta, timezone

import pytest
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

REJECTED = {
    "confirmed": "Booking already confirmed",
    "cancelled": "Cancelled bookings cannot be confirmed",
}

# ids that are valid ObjectIds (unknown) or not valid at all
bad_ids = st.one_of(
    st.binary(min_size=12, max_size=12).map(lambda b: str(ObjectId(b))),
    st.text(alphabet="abcdefghijklmnopqrstuvwxyzXYZ_-0123456789", min_size=1, max_size=30)
    .filter(lambda s: not ObjectId.is_valid(s)),
)


def _setup(status, offset_min, duration):
    tenant, admin = ObjectId(), ObjectId()
    repos = make_repos()

    async def seed():
        await seed_tenant(repos, "t", "UTC", tenant_id=tenant, name="T")
        p = await seed_provider(repos, tenant, name="Ann")
        s = await seed_service(repos, tenant, provider_id=p)
        start = START + timedelta(minutes=offset_min)
        return await seed_booking(repos, tenant, s, p, start, start + timedelta(minutes=duration),
                                  provider_id=p, status=status)

    b = asyncio.run(seed())
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tenant, admin, "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return repos, tenant, b, TestClient(app)


def _raw(repos, tenant, b):
    return asyncio.run(repos.bookings.read_item(str(b), str(tenant)))


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    status=st.sampled_from(sorted(REJECTED)),
    offset_min=st.integers(min_value=0, max_value=60 * 24 * 30),
    duration=st.sampled_from([15, 30, 45, 60]),
)
def test_rejected_status_leaves_booking_unchanged(status, offset_min, duration):
    repos, tenant, b, client = _setup(status, offset_min, duration)
    before = copy.deepcopy(_raw(repos, tenant, b))
    calls = []
    orig = bs.on_booking_confirmed
    bs.on_booking_confirmed = lambda x: calls.append(x)
    try:
        resp = client.post(f"/api/admin/bookings/{b}/confirm")
    finally:
        bs.on_booking_confirmed = orig
    assert resp.status_code == 409
    assert resp.json()["detail"] == REJECTED[status]
    assert _raw(repos, tenant, b) == before
    assert calls == []


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    bad=bad_ids,
    status=st.sampled_from(["pending", "confirmed", "cancelled"]),
)
def test_unknown_or_invalid_id_is_404_and_changes_nothing(bad, status):
    repos, tenant, b, client = _setup(status, 0, 30)
    if bad == str(b):
        return
    before = copy.deepcopy(_raw(repos, tenant, b))
    calls = []
    orig = bs.on_booking_confirmed
    bs.on_booking_confirmed = lambda x: calls.append(x)
    try:
        resp = client.post(f"/api/admin/bookings/{bad}/confirm")
    finally:
        bs.on_booking_confirmed = orig
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Booking not found"
    assert _raw(repos, tenant, b) == before
    assert calls == []
