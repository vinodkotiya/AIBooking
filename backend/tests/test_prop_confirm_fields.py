"""Feature: admin-confirm-booking, Property 5: Other fields are preserved

**Validates: Requirements 1.3, 5.3**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo import codec
from app.repo.booking_service import BookingService
from app.routers.admin_bookings import _serialize
from tests.fakes.fake_container import make_fake_container

NOW = datetime(2025, 3, 1, tzinfo=timezone.utc)
BASE = datetime(2025, 3, 4, 8, 0, tzinfo=timezone.utc)
CHANGED = {"status", "confirmed_at", "confirmed_by"}
STORAGE = {"_etag", "_ts", "_rid", "_self", "_attachments"}


def _strip(item: dict) -> dict:
    return {k: v for k, v in item.items() if k not in CHANGED | STORAGE}


async def _run(offset, duration, name, email, phone, price, tzname):
    svc = BookingService(make_fake_container("bookings"), make_fake_container("slot_claims"))
    tid, admin, rid = ObjectId(), ObjectId(), ObjectId()
    start = BASE + timedelta(minutes=15 * offset)
    end = start + timedelta(minutes=duration)
    doc = {
        "_id": ObjectId(), "tenant_id": tid, "service_id": ObjectId(), "resource_id": rid,
        "provider_id": ObjectId(), "customer_name": name, "customer_email": email,
        "customer_phone": phone, "duration_minutes": duration, "price": price,
        "currency": "USD", "start_datetime": start, "end_datetime": end,
        "buffer_end_datetime": end, "status": "pending", "created_at": NOW,
    }
    await svc.create_booking(tid, rid, doc, start, end, NOW)

    before = await svc.bookings.read_item(str(doc["_id"]), str(tid))
    out = await svc.confirm_booking(tid, doc["_id"], admin)
    after = await svc.bookings.read_item(str(doc["_id"]), str(tid))

    # Stored item: only status/confirmed_* (and storage metadata) differ.
    assert _strip(after) == _strip(before)
    assert after["status"] == "confirmed"

    # Returned document matches the stored one for all other fields.
    assert _strip(codec.to_item(out)) == _strip(before)

    # Serialized response differs from the pre-confirmation row only by status.
    tz = ZoneInfo(tzname)
    pre = _serialize(codec.from_item(before), None, None, tz)
    post = _serialize(out, None, None, tz)
    assert post.pop("status") == "confirmed"
    assert pre.pop("status") == "pending"
    assert post == pre
    assert set(post) .isdisjoint({"confirmed_at", "confirmed_by"})


@settings(max_examples=100, deadline=None)
@given(
    offset=st.integers(0, 20),
    duration=st.sampled_from([15, 30, 45, 60]),
    name=st.text(min_size=1, max_size=20),
    email=st.emails(),
    phone=st.one_of(st.none(), st.text(min_size=1, max_size=15)),
    price=st.one_of(st.none(), st.decimals(min_value=0, max_value=10000, places=2).map(
        lambda d: __import__("bson").Decimal128(d))),
    tzname=st.sampled_from(["UTC", "Europe/London", "Asia/Tokyo", "America/New_York"]),
)
def test_confirm_preserves_other_fields(offset, duration, name, email, phone, price, tzname):
    """Feature: admin-confirm-booking, Property 5: Other fields are preserved"""
    asyncio.run(_run(offset, duration, name, email, phone, price, tzname))
