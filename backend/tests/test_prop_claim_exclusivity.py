"""Feature: deploy-and-onboarding, Property 1: Claim exclusivity under concurrency

**Validates: Requirements 2.1, 2.2, 2.8**
"""
import asyncio
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo.booking_service import BookingService, SlotTaken
from app.repo.claims import claim_cells, claim_id
from tests.fakes.fake_container import make_fake_container

BASE = datetime(2025, 3, 4, 10, 0, tzinfo=timezone.utc)
NOW = datetime(2025, 3, 1, tzinfo=timezone.utc)

# (resource index, start offset minutes, occupied duration minutes incl. buffer)
request = st.tuples(
    st.integers(0, 1),
    st.integers(0, 120).map(lambda n: n * 5 % 125),
    st.integers(1, 12).map(lambda n: n * 5),
)


def _doc(tid, rid, start, buf_end):
    return {
        "_id": ObjectId(), "tenant_id": tid, "service_id": ObjectId(), "resource_id": rid,
        "customer_name": "A", "customer_email": "a@b.c",
        "start_datetime": start, "end_datetime": start + timedelta(minutes=5),
        "buffer_end_datetime": buf_end, "status": "confirmed", "created_at": NOW,
    }


async def _run(reqs):
    bookings = make_fake_container("bookings")
    claims = make_fake_container("slot_claims")
    svc = BookingService(bookings, claims)
    tid = ObjectId()
    rids = [ObjectId(), ObjectId()]
    items = []
    for r, off, dur in reqs:
        s = BASE + timedelta(minutes=off)
        b = s + timedelta(minutes=dur)
        items.append((rids[r], s, b, _doc(tid, rids[r], s, b)))
    res = await asyncio.gather(
        *[svc.create_booking(tid, rid, d, s, b, NOW) for rid, s, b, d in items],
        return_exceptions=True,
    )
    return tid, items, res, bookings, claims


def _check(tid, items, res, bookings, claims):
    winners = []
    for it, r in zip(items, res):
        if isinstance(r, Exception):
            assert isinstance(r, SlotTaken), repr(r)
        else:
            winners.append(it)
    # winners on the same resource never overlap (in time or in claim cells)
    for i, a in enumerate(winners):
        for b in winners[i + 1:]:
            if a[0] != b[0]:
                continue
            assert a[2] <= b[1] or b[2] <= a[1]
            assert not set(claim_cells(a[1], a[2])) & set(claim_cells(b[1], b[2]))
    # stored bookings are exactly the winners
    stored = bookings._data.get(str(tid), {})
    assert set(stored) == {str(w[3]["_id"]) for w in winners}
    # stored claims are exactly the winners' cells, each owned by its booking; no loser leaks
    expected = {}
    for rid, s, b, d in winners:
        for c in claim_cells(s, b):
            expected[claim_id(rid, c)] = str(d["_id"])
    got = {cid: v["booking_id"] for cid, v in claims._data.get(str(tid), {}).items()}
    assert got == expected


@settings(max_examples=100, deadline=None)
@given(st.lists(request, min_size=1, max_size=8))
def test_claims_exclusive_and_consistent(reqs):
    _check(*asyncio.run(_run(reqs)))


@settings(max_examples=100, deadline=None)
@given(
    st.lists(st.integers(1, 12).map(lambda n: n * 5), min_size=2, max_size=8),
    st.integers(0, 120),
)
def test_same_start_cell_exactly_one_wins(durations, off):
    # All requests start at the same instant on one resource: they contend on the same lowest cell.
    reqs = [(0, off, d) for d in durations]
    tid, items, res, bookings, claims = asyncio.run(_run(reqs))
    _check(tid, items, res, bookings, claims)
    assert sum(not isinstance(r, Exception) for r in res) == 1


@settings(max_examples=100, deadline=None)
@given(st.lists(st.integers(0, 120).map(lambda n: n * 5 % 125), min_size=2, max_size=6), st.integers(1, 12))
def test_different_resources_never_conflict(offsets, dur):
    # Identical intervals, each on its own resource: all must succeed.
    async def go():
        bookings = make_fake_container("bookings")
        claims = make_fake_container("slot_claims")
        svc = BookingService(bookings, claims)
        tid = ObjectId()
        s = BASE + timedelta(minutes=offsets[0])
        b = s + timedelta(minutes=dur * 5)
        rids = [ObjectId() for _ in offsets]
        return await asyncio.gather(
            *[svc.create_booking(tid, r, _doc(tid, r, s, b), s, b, NOW) for r in rids]
        )

    out = asyncio.run(go())
    assert len(out) == len(offsets)
