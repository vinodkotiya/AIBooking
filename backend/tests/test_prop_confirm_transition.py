"""Feature: admin-confirm-booking, Property 1: Confirm only transitions pending to confirmed

**Validates: Requirements 1.1, 1.2**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo.booking_service import (
    AlreadyConfirmed,
    BookingService,
    CancelledNotConfirmable,
)
from tests.fakes.fake_container import make_fake_container

NOW = datetime(2025, 3, 1, tzinfo=timezone.utc)
BASE = datetime(2025, 3, 4, 8, 0, tzinfo=timezone.utc)


async def _run(status, offset, duration, name):
    svc = BookingService(make_fake_container("bookings"), make_fake_container("slot_claims"))
    tid, admin, rid = ObjectId(), ObjectId(), ObjectId()
    start = BASE + timedelta(minutes=15 * offset)
    end = start + timedelta(minutes=duration)
    doc = {
        "_id": ObjectId(), "tenant_id": tid, "service_id": ObjectId(), "resource_id": rid,
        "customer_name": name, "customer_email": "a@b.c",
        "start_datetime": start, "end_datetime": end, "buffer_end_datetime": end,
        "status": status, "created_at": NOW,
    }
    await svc.create_booking(tid, rid, doc, start, end, NOW)

    before = datetime.now(timezone.utc)
    if status == "pending":
        out = await svc.confirm_booking(tid, doc["_id"], admin)
        assert out["status"] == "confirmed"
        assert out["confirmed_by"] == admin
        assert out["confirmed_at"].utcoffset() == timedelta(0)
        assert out["confirmed_at"] >= before
        stored = await svc.bookings.read_item(str(doc["_id"]), str(tid))
        assert stored["status"] == "confirmed"
        assert stored.get("confirmed_at") is not None
    else:
        expected = AlreadyConfirmed if status == "confirmed" else CancelledNotConfirmable
        with pytest.raises(expected):
            await svc.confirm_booking(tid, doc["_id"], admin)
        stored = await svc.bookings.read_item(str(doc["_id"]), str(tid))
        assert stored["status"] == status
        assert stored.get("confirmed_at") is None
        assert stored.get("confirmed_by") is None


@settings(max_examples=100, deadline=None)
@given(
    status=st.sampled_from(["pending", "confirmed", "cancelled"]),
    offset=st.integers(0, 20),
    duration=st.sampled_from([15, 30, 45, 60]),
    name=st.text(min_size=1, max_size=20),
)
def test_confirm_only_transitions_pending_to_confirmed(status, offset, duration, name):
    """Feature: admin-confirm-booking, Property 1: Confirm only transitions pending to confirmed"""
    asyncio.run(_run(status, offset, duration, name))
