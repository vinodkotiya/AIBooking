import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId

from app.repo.booking_service import AlreadyCancelled, BookingNotFound, BookingService, SlotTaken
from app.repo.claims import CELL_MIN, claim_cells, claim_id
from tests.fakes.fake_container import make_fake_container

T0 = datetime(2025, 3, 4, 10, 0, tzinfo=timezone.utc)
NOW = datetime(2025, 3, 1, tzinfo=timezone.utc)


def setup():
    bookings = make_fake_container("bookings")
    claims = make_fake_container("slot_claims")
    return BookingService(bookings, claims), bookings, claims


def doc(tid, rid, start, end, buf=None):
    return {
        "_id": ObjectId(), "tenant_id": tid, "service_id": ObjectId(), "resource_id": rid,
        "customer_name": "A", "customer_email": "a@b.c",
        "start_datetime": start, "end_datetime": end, "buffer_end_datetime": buf or end,
        "status": "confirmed", "created_at": NOW,
    }


def live(bookings, tid):
    return [b for b in bookings._data.get(str(tid), {}).values() if b["status"] != "cancelled"]


def test_claim_cells():
    assert list(claim_cells(T0, T0 + timedelta(minutes=30))) == [
        c for c in claim_cells(T0, T0 + timedelta(minutes=30))
    ]
    assert len(claim_cells(T0, T0 + timedelta(minutes=30))) == 2
    assert len(claim_cells(T0, T0)) == 1
    assert len(claim_cells(T0 + timedelta(minutes=5), T0 + timedelta(minutes=20))) == 2
    assert claim_id("r", 5) == "r:5" and CELL_MIN == 15


async def test_create_and_conflict():
    svc, bookings, claims = setup()
    tid, rid = ObjectId(), ObjectId()
    d1 = doc(tid, rid, T0, T0 + timedelta(minutes=30))
    await svc.create_booking(tid, rid, d1, T0, d1["buffer_end_datetime"], NOW)
    assert len(claims._data[str(tid)]) == 2
    d2 = doc(tid, rid, T0 + timedelta(minutes=15), T0 + timedelta(minutes=45))
    with pytest.raises(SlotTaken):
        await svc.create_booking(tid, rid, d2, d2["start_datetime"], d2["end_datetime"], NOW)
    assert len(live(bookings, tid)) == 1
    assert len(claims._data[str(tid)]) == 2  # failed request released only its own claims


async def test_failure_releases_claims():
    svc, bookings, claims = setup()
    tid, rid = ObjectId(), ObjectId()
    d1 = doc(tid, rid, T0, T0 + timedelta(minutes=30))
    bookings.fail_on("create_item", 1, RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        await svc.create_booking(tid, rid, d1, T0, d1["end_datetime"], NOW)
    assert not claims._data.get(str(tid))
    await svc.create_booking(tid, rid, d1, T0, d1["end_datetime"], NOW)


async def test_concurrent_overlapping_one_wins():
    svc, bookings, claims = setup()
    tid, rid = ObjectId(), ObjectId()
    docs = [doc(tid, rid, T0, T0 + timedelta(minutes=30)) for _ in range(5)]
    docs.append(doc(tid, rid, T0 + timedelta(minutes=15), T0 + timedelta(minutes=45)))
    res = await asyncio.gather(
        *[svc.create_booking(tid, rid, d, d["start_datetime"], d["end_datetime"], NOW) for d in docs],
        return_exceptions=True,
    )
    assert sum(not isinstance(r, Exception) for r in res) == 1
    assert all(isinstance(r, SlotTaken) for r in res if isinstance(r, Exception))
    assert len(live(bookings, tid)) == 1


async def test_cancel_releases_and_rebook():
    svc, bookings, claims = setup()
    tid, rid = ObjectId(), ObjectId()
    d1 = doc(tid, rid, T0, T0 + timedelta(minutes=30))
    await svc.create_booking(tid, rid, d1, T0, d1["end_datetime"], NOW)
    out = await svc.cancel_booking(tid, d1["_id"])
    assert out["status"] == "cancelled"
    assert not claims._data[str(tid)]
    with pytest.raises(AlreadyCancelled):
        await svc.cancel_booking(tid, d1["_id"])
    with pytest.raises(BookingNotFound):
        await svc.cancel_booking(tid, ObjectId())
    d2 = doc(tid, rid, T0, T0 + timedelta(minutes=30))
    await svc.create_booking(tid, rid, d2, T0, d2["end_datetime"], NOW)


async def test_concurrent_cancel_one_wins():
    svc, bookings, claims = setup()
    tid, rid = ObjectId(), ObjectId()
    d1 = doc(tid, rid, T0, T0 + timedelta(minutes=30))
    await svc.create_booking(tid, rid, d1, T0, d1["end_datetime"], NOW)
    res = await asyncio.gather(
        svc.cancel_booking(tid, d1["_id"]), svc.cancel_booking(tid, d1["_id"]),
        return_exceptions=True,
    )
    assert sum(isinstance(r, AlreadyCancelled) for r in res) == 1
    assert sum(isinstance(r, dict) for r in res) == 1


async def test_orphan_claim_reclaimed_after_cancel():
    svc, bookings, claims = setup()
    tid, rid = ObjectId(), ObjectId()
    d1 = doc(tid, rid, T0, T0 + timedelta(minutes=15))
    await svc.create_booking(tid, rid, d1, T0, d1["end_datetime"], NOW)
    # simulate failed claim release after cancel: mark cancelled, keep claim
    item = dict(bookings._data[str(tid)][str(d1["_id"])])
    item["status"] = "cancelled"
    await bookings.replace_item(item["id"], item)
    later = NOW + timedelta(minutes=5)
    d2 = doc(tid, rid, T0, T0 + timedelta(minutes=15))
    await svc.create_booking(tid, rid, d2, T0, d2["end_datetime"], later)
    # fresh claim (<60s) is not reclaimed
    d3 = doc(tid, rid, T0, T0 + timedelta(minutes=15))
    with pytest.raises(SlotTaken):
        await svc.create_booking(tid, rid, d3, T0, d3["end_datetime"], later)
