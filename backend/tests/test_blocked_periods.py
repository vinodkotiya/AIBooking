"""Property test for blocked period round trip (Requirements 12.4, 12.5)."""
from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.domain.slot_loader import slots_for
from app.domain.timeutil import local_to_utc
from app.routers.admin_availability import router as availability_router
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service

ZONES = ["UTC", "Europe/Paris", "America/New_York", "Asia/Tokyo", "Australia/Sydney"]
NOW = datetime(2000, 1, 1, tzinfo=timezone.utc)


def _t(minutes: int) -> time:
    return time(minutes // 60, minutes % 60)


quarter = st.integers(0, 24 * 4 - 1).map(lambda q: q * 15)
windows = st.tuples(quarter, quarter).filter(lambda p: p[0] < p[1])
# Dates include 2024 DST transitions for the sampled zones.
days = st.dates(min_value=date(2024, 1, 1), max_value=date(2024, 12, 31))


# Feature: multi-tenant-booking-mvp, Property 20: Blocked period round trip
@settings(max_examples=100, deadline=None)
@given(
    tz_name=st.sampled_from(ZONES),
    day=days,
    window=windows,
    block=windows,
    duration=st.sampled_from([15, 30, 45, 60]),
    buffer=st.sampled_from([0, 15, 30]),
    via_provider=st.booleans(),
)
def test_blocked_period_round_trip(tz_name, day, window, block, duration, buffer, via_provider):
    """**Validates: Requirements 12.4, 12.5**"""
    tenant_id, provider_id, service_id = ObjectId(), ObjectId(), ObjectId()
    repos = make_repos()
    tenant = {"_id": tenant_id, "tenant_id": tenant_id, "timezone": tz_name}
    weekly = [{"weekday": day.weekday(), "start": _t(window[0]).isoformat(), "end": _t(window[1]).isoformat()}]
    service = {
        "_id": service_id, "tenant_id": tenant_id, "kind": "service", "active": True,
        "buffer_minutes": buffer, "durations": [duration],
        "provider_id": provider_id if via_provider else None,
        "weekly_hours": [] if via_provider else weekly,
    }

    async def seed():
        await seed_service(
            repos, tenant_id, _id=service_id, buffer_minutes=buffer, durations=[duration],
            provider_id=service["provider_id"], weekly_hours=service["weekly_hours"],
        )
        if via_provider:
            await seed_provider(repos, tenant_id, _id=provider_id, name="p", weekly_hours=weekly)

    asyncio.run(seed())
    app = FastAPI()
    app.include_router(availability_router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tenant_id, ObjectId(), "admin")
    client = TestClient(app)

    def slots() -> list[datetime]:
        return asyncio.run(slots_for(repos, tenant, service, day, duration, NOW))

    before = slots()

    body = {
        "date": day.isoformat(),
        "start_time": _t(block[0]).isoformat(),
        "end_time": _t(block[1]).isoformat(),
        "type": "blocked",
    }
    body["provider_id" if via_provider else "service_id"] = str(provider_id if via_provider else service_id)
    resp = client.post("/api/admin/availability", json=body)
    assert resp.status_code == 201, resp.text
    entry_id = resp.json()["id"]

    during = slots()
    tz = ZoneInfo(tz_name)
    b_s = local_to_utc(day, _t(block[0]), tz)
    b_e = local_to_utc(day, _t(block[1]), tz)
    occupy = timedelta(minutes=duration + buffer)
    if b_s is None or b_e is None:
        expected = before  # nonexistent local time: engine ignores the period
    else:
        expected = [s for s in before if not (b_s < s + occupy and b_e > s)]
    assert during == expected
    # No remaining slot overlaps the blocked period.
    if b_s is not None and b_e is not None:
        assert all(not (b_s < s + occupy and b_e > s) for s in during)

    assert client.delete(f"/api/admin/availability/{entry_id}").status_code == 204
    assert slots() == before
