"""Feature: deploy-and-onboarding, Property 3: Booking failure leaves no claims

**Validates: Requirements 2.3, 2.4**
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo.booking_service import BookingService, SlotTaken
from app.repo.claims import claim_cells
from tests.fakes.fake_container import make_fake_container

NOW = datetime(2025, 3, 1, tzinfo=timezone.utc)
BASE = datetime(2025, 3, 4, 0, 0, tzinfo=timezone.utc)


class Boom(Exception):
    pass


def make_doc(tid, rid, start, end):
    return {
        "_id": ObjectId(), "tenant_id": tid, "service_id": ObjectId(), "resource_id": rid,
        "customer_name": "A", "customer_email": "a@b.c",
        "start_datetime": start, "end_datetime": end, "buffer_end_datetime": end,
        "status": "confirmed", "created_at": NOW,
    }


def setup():
    bookings = make_fake_container("bookings")
    claims = make_fake_container("slot_claims")
    return BookingService(bookings, claims), bookings, claims


def interval(offset_min, length_min):
    start = BASE + timedelta(minutes=offset_min)
    return start, start + timedelta(minutes=length_min)


intervals = st.tuples(st.integers(0, 600), st.integers(15, 150))


async def _fail_then_retry(offset, length, mode, nth_seed):
    svc, bookings, claims = setup()
    tid, rid = ObjectId(), ObjectId()
    start, end = interval(offset, length)
    n_cells = len(claim_cells(start, end))
    d = make_doc(tid, rid, start, end)
    if mode == "booking_write":
        bookings.fail_on("create_item", 1, Boom("booking"))
    else:
        bookings_nth = (nth_seed % n_cells) + 1
        claims.fail_on("create_item", bookings_nth, Boom("claim"))
    with pytest.raises(Boom):
        await svc.create_booking(tid, rid, d, start, end, NOW)
    assert not claims._data.get(str(tid))
    assert not bookings._data.get(str(tid))
    # the same slot can be booked afterwards
    d2 = make_doc(tid, rid, start, end)
    await svc.create_booking(tid, rid, d2, start, end, NOW)
    assert len(bookings._data[str(tid)]) == 1
    assert len(claims._data[str(tid)]) == n_cells


@settings(max_examples=100, deadline=None)
@given(iv=intervals, mode=st.sampled_from(["booking_write", "claim_write"]), nth=st.integers(0, 50))
def test_injected_failure_leaves_no_claims(iv, mode, nth):
    """Feature: deploy-and-onboarding, Property 3: Booking failure leaves no claims"""
    asyncio.run(_fail_then_retry(iv[0], iv[1], mode, nth))


async def _conflict_midway(offset, length, blocker_pick):
    svc, bookings, claims = setup()
    tid, rid = ObjectId(), ObjectId()
    start, end = interval(offset, length)
    cells = list(claim_cells(start, end))
    cell = cells[blocker_pick % len(cells)]
    # existing live booking occupying exactly one cell of the target range
    b_start = datetime.fromtimestamp(cell * 15 * 60, tz=timezone.utc)
    b_end = b_start + timedelta(minutes=15)
    blocker = make_doc(tid, rid, b_start, b_end)
    await svc.create_booking(tid, rid, blocker, b_start, b_end, NOW)
    before = set(claims._data[str(tid)])
    assert before == {f"{rid}:{c}" for c in claim_cells(b_start, b_end)}

    d = make_doc(tid, rid, start, end)
    with pytest.raises(SlotTaken):
        await svc.create_booking(tid, rid, d, start, end, NOW)
    # earlier acquired claims were released; only the blocker's claims remain
    assert set(claims._data[str(tid)]) == before
    assert set(bookings._data[str(tid)]) == {str(blocker["_id"])}


@settings(max_examples=100, deadline=None)
@given(iv=intervals, pick=st.integers(0, 50))
def test_claim_conflict_midway_releases_earlier_claims(iv, pick):
    """Feature: deploy-and-onboarding, Property 3: Booking failure leaves no claims"""
    asyncio.run(_conflict_midway(iv[0], iv[1], pick))
