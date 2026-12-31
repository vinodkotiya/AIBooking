"""Feature: admin-confirm-booking, Property 4: Concurrent confirm and cancel yield one state

**Validates: Requirements 1.4, 3.1, 3.2**
"""
import asyncio
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo.booking_service import (
    AlreadyCancelled,
    BookingService,
    CancelledNotConfirmable,
)
from tests.fakes.fake_container import make_fake_container

NOW = datetime(2025, 3, 1, tzinfo=timezone.utc)
BASE = datetime(2025, 3, 4, 0, 0, tzinfo=timezone.utc)

intervals = st.tuples(
    st.integers(0, 200),  # start offset, minutes
    st.integers(1, 180),  # duration, minutes
    st.integers(0, 30),   # buffer, minutes
)


async def _delayed(n, coro_fn):
    for _ in range(n):
        await asyncio.sleep(0)
    return await coro_fn()


@settings(max_examples=100, deadline=None)
@given(
    iv=intervals,
    confirm_first=st.booleans(),
    delay=st.integers(0, 4),
)
def test_concurrent_confirm_and_cancel_yield_one_state(iv, confirm_first, delay):
    # Same delay for both keeps the calls overlapping: both read before either writes.
    confirm_delay = cancel_delay = delay
    async def run():
        bookings = make_fake_container("bookings")
        claims = make_fake_container("slot_claims")
        svc = BookingService(bookings, claims)
        tid, rid, admin = ObjectId(), ObjectId(), ObjectId()
        off, dur, buf = iv
        start = BASE + timedelta(minutes=off)
        end = start + timedelta(minutes=dur)
        doc = {
            "_id": ObjectId(), "tenant_id": tid, "service_id": ObjectId(), "resource_id": rid,
            "customer_name": "A", "customer_email": "a@b.c",
            "start_datetime": start, "end_datetime": end,
            "buffer_end_datetime": end + timedelta(minutes=buf),
            "status": "pending", "created_at": NOW,
        }
        await svc.create_booking(tid, rid, doc, start, doc["buffer_end_datetime"], NOW)
        n_claims = len(claims._data[str(tid)])
        assert n_claims > 0

        jobs = [
            ("confirm", _delayed(confirm_delay, lambda: svc.confirm_booking(tid, doc["_id"], admin))),
            ("cancel", _delayed(cancel_delay, lambda: svc.cancel_booking(tid, doc["_id"]))),
        ]
        if not confirm_first:
            jobs.reverse()
        results = await asyncio.gather(*(j[1] for j in jobs), return_exceptions=True)
        out = {name: r for (name, _), r in zip(jobs, results)}

        confirm_r, cancel_r = out["confirm"], out["cancel"]
        confirm_ok = isinstance(confirm_r, dict)
        cancel_ok = isinstance(cancel_r, dict)
        # exactly one success
        assert confirm_ok != cancel_ok, out
        final = bookings._data[str(tid)][str(doc["_id"])]["status"]
        if confirm_ok:
            assert final == "confirmed"
            assert isinstance(cancel_r, AlreadyCancelled)
            assert len(claims._data[str(tid)]) == n_claims
        else:
            assert final == "cancelled"
            assert isinstance(confirm_r, CancelledNotConfirmable)
            assert len(claims._data.get(str(tid), {})) == 0

    asyncio.run(run())
