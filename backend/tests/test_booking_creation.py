"""Property test for booking creation invariants.

Feature: multi-tenant-booking-mvp, Property 9: Booking creation invariants
**Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.6, 15.5, 8.1, 8.2**
"""
from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from decimal import Decimal

from hypothesis import HealthCheck, given, settings, strategies as st

from app.ratelimit import default_limiter
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service_v2, seed_tenant

ZONES = ["UTC", "America/New_York", "Europe/Berlin", "Asia/Kolkata", "Australia/Sydney"]
WINDOW_START = time(9, 0)
WINDOW_END = time(17, 0)
BASE_DATE = date(2035, 1, 1)  # far future so "not in the past" never interferes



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


def _setup(tz_name: str, duration: int, buffer: int, booking_type: str):
    repos = make_repos()
    prepay = booking_type == "prepay"

    async def seed():
        tid = await seed_tenant(repos, "acme", tz=tz_name, name="T")
        pid = await seed_provider(
            repos, tid, name="Pat", buffer_minutes=buffer,
            weekly_hours=[
                {"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)
            ],
        )
        sid = await seed_service_v2(
            repos, tid, pid,
            name="Svc",
            description="d",
            duration_prices=[
                {"duration_minutes": duration, "price": Decimal("10") if prepay else Decimal("0")}
            ],
            booking_type=booking_type,
            session_type="in_person",
            meeting_link=None,
            location="Room 1",
            payment_url="https://pay.example.com/x" if prepay else None,
        )
        return tid, pid, sid
    tenant_id, provider_id, service_id = asyncio.run(seed())
    repos.provider_id = provider_id
    return repos, make_client(repos), tenant_id, service_id

def _body(provider_id, service_id, start: datetime, duration: int, as_utc: bool):
    shown = start.astimezone(UTC) if as_utc else start
    return {
        "provider_id": str(provider_id),
        "service_id": str(service_id),
        "start_datetime": shown.isoformat(),
        "duration": duration,
        "customer_name": "Jane Doe",
        "customer_email": "jane@example.com",
        "customer_phone": "+1555000111",
    }


def _all_bookings(repos, tenant_id) -> list[dict]:
    return asyncio.run(repos.scoped("bookings", tenant_id).list())


common = dict(
    tz_name=st.sampled_from(ZONES),
    duration=st.sampled_from([15, 30, 45, 60]),
    buffer=st.sampled_from([0, 5, 15]),
    booking_type=st.sampled_from(["free", "prepay"]),
    day=st.integers(min_value=0, max_value=400),
    as_utc=st.booleans(),
)

cfg = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@cfg
@given(slot_index=st.integers(min_value=0, max_value=31), **common)
def test_property_9_valid_slot_creates_booking(
    tz_name, duration, buffer, booking_type, day, as_utc, slot_index
):
    """Feature: multi-tenant-booking-mvp, Property 9: Booking creation invariants"""
    default_limiter.reset()
    repos, client, tenant_id, service_id = _setup(tz_name, duration, buffer, booking_type)
    tz = ZoneInfo(tz_name)
    local_date = BASE_DATE + timedelta(days=day)
    last_start = (8 * 60) - duration  # minutes after 09:00
    minutes = (slot_index * 15) % (last_start // 15 * 15 + 1)
    minutes -= minutes % 15
    start = datetime.combine(local_date, WINDOW_START, tzinfo=tz) + timedelta(minutes=minutes)

    before = datetime.now(UTC)
    resp = client.post(
        "/api/public/tenants/acme/bookings", json=_body(repos.provider_id, service_id, start, duration, as_utc)
    )
    after = datetime.now(UTC)
    assert resp.status_code == 201, resp.text

    docs = _all_bookings(repos, tenant_id)
    assert len(docs) == 1
    doc = docs[0]
    start_utc = start.astimezone(UTC)
    assert doc["tenant_id"] == tenant_id
    assert doc["start_datetime"].utcoffset() == timedelta(0)
    assert doc["end_datetime"].utcoffset() == timedelta(0)
    assert doc["start_datetime"] == start_utc
    assert doc["end_datetime"] == start_utc + timedelta(minutes=duration)
    created = doc["created_at"]
    assert created.utcoffset() == timedelta(0)
    assert before - timedelta(seconds=1) <= created <= after + timedelta(seconds=1)
    assert doc["provider_id"] == repos.provider_id
    assert doc["service_id"] == service_id
    assert doc["duration_minutes"] == duration
    assert doc["currency"] == "CAD"
    assert doc["schema_version"] == 2
    if booking_type == "free":
        assert doc["status"] == "confirmed"
    else:
        assert doc["status"] == "pending"


@cfg
@given(
    kind=st.sampled_from(["off_grid", "before_open", "after_close", "overruns_close"]),
    offset=st.integers(min_value=1, max_value=14),
    **common,
)
def test_property_9_non_slot_start_returns_409_and_stores_nothing(
    tz_name, duration, buffer, booking_type, day, as_utc, kind, offset
):
    """Feature: multi-tenant-booking-mvp, Property 9: Booking creation invariants"""
    default_limiter.reset()
    repos, client, tenant_id, service_id = _setup(tz_name, duration, buffer, booking_type)
    tz = ZoneInfo(tz_name)
    local_date = BASE_DATE + timedelta(days=day)
    midnight = datetime.combine(local_date, time(0, 0), tzinfo=tz)
    if kind == "off_grid":  # inside the window but not on the 15-minute grid
        start = midnight + timedelta(hours=10, minutes=offset)
    elif kind == "before_open":
        start = midnight + timedelta(hours=9) - timedelta(minutes=15 * offset)
    elif kind == "after_close":
        start = midnight + timedelta(hours=17, minutes=15 * offset)
    else:  # starts on the grid but ends after closing time
        k = offset % (duration // 15)  # 0..n-1, so start + duration > 17:00
        start = midnight + timedelta(hours=17) - timedelta(minutes=15 * k)
    if kind == "off_grid" and offset % 15 == 0:
        return

    resp = client.post(
        "/api/public/tenants/acme/bookings", json=_body(repos.provider_id, service_id, start, duration, as_utc)
    )
    assert resp.status_code == 409, resp.text
    assert _all_bookings(repos, tenant_id) == []
