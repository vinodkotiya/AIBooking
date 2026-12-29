"""Feature: deploy-and-onboarding, Property 4: Cancel releases claims, stale ETag does not

**Validates: Requirements 2.5, 2.6, 2.7**
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from azure.cosmos.exceptions import CosmosAccessConditionFailedError
from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo.booking_service import AlreadyCancelled, BookingService
from app.repo.claims import claim_cells, claim_id
from tests.fakes.fake_container import make_fake_container

NOW = datetime(2025, 3, 1, tzinfo=timezone.utc)
BASE = datetime(2025, 3, 4, 0, 0, tzinfo=timezone.utc)

intervals = st.tuples(
    st.integers(0, 200),   # start offset, minutes
    st.integers(1, 180),   # duration, minutes
    st.integers(0, 30),    # buffer, minutes
)


def _setup():
    bookings = make_fake_container("bookings")
    claims = make_fake_container("slot_claims")
    return BookingService(bookings, claims), bookings, claims


def _doc(tid, rid, iv):
    off, dur, buf = iv
    start = BASE + timedelta(minutes=off)
    end = start + timedelta(minutes=dur)
    return {
        "_id": ObjectId(), "tenant_id": tid, "service_id": ObjectId(), "resource_id": rid,
        "customer_name": "A", "customer_email": "a@b.c",
        "start_datetime": start, "end_datetime": end,
        "buffer_end_datetime": end + timedelta(minutes=buf),
        "status": "confirmed", "created_at": NOW,
    }


async def _create(svc, tid, rid, iv):
    d = _doc(tid, rid, iv)
    await svc.create_booking(tid, rid, d, d["start_datetime"], d["buffer_end_datetime"], NOW)
    return d


def _claim_count(claims, tid):
    return len(claims._data.get(str(tid), {}))


def _expected_ids(rid, d):
    return {claim_id(rid, c) for c in claim_cells(d["start_datetime"], d["buffer_end_datetime"])}


@settings(max_examples=100, deadline=None)
@given(iv=intervals)
def test_cancel_releases_claims_and_is_idempotent_error(iv):
    async def run():
        svc, bookings, claims = _setup()
        tid, rid = ObjectId(), ObjectId()
        d = await _create(svc, tid, rid, iv)
        assert set(claims._data[str(tid)]) == _expected_ids(rid, d)
        out = await svc.cancel_booking(tid, d["_id"])
        assert out["status"] == "cancelled"
        assert bookings._data[str(tid)][str(d["_id"])]["status"] == "cancelled"
        assert _claim_count(claims, tid) == 0
        with pytest.raises(AlreadyCancelled):
            await svc.cancel_booking(tid, d["_id"])
        # slot can be re-booked
        await _create(svc, tid, rid, iv)

    asyncio.run(run())


@settings(max_examples=100, deadline=None)
@given(iv=intervals)
def test_stale_etag_injected_412_keeps_claims(iv):
    async def run():
        svc, bookings, claims = _setup()
        tid, rid = ObjectId(), ObjectId()
        d = await _create(svc, tid, rid, iv)
        before = set(claims._data[str(tid)])
        bookings.fail_on("replace_item", 1, CosmosAccessConditionFailedError(status_code=412, message="stale"))
        with pytest.raises(AlreadyCancelled):
            await svc.cancel_booking(tid, d["_id"])
        assert set(claims._data[str(tid)]) == before
        assert bookings._data[str(tid)][str(d["_id"])]["status"] == "confirmed"

    asyncio.run(run())


@settings(max_examples=100, deadline=None)
@given(iv=intervals)
def test_concurrent_writer_changes_etag_keeps_claims(iv):
    async def run():
        svc, bookings, claims = _setup()
        tid, rid = ObjectId(), ObjectId()
        d = await _create(svc, tid, rid, iv)
        before = set(claims._data[str(tid)])
        orig_read = bookings.read_item

        async def read_then_write(item, partition_key):
            raw = await orig_read(item, partition_key)
            other = dict(raw)
            other["customer_name"] = "Changed"
            await bookings.replace_item(item, other)  # bumps _etag after our read
            return raw

        bookings.read_item = read_then_write
        with pytest.raises(AlreadyCancelled):
            await svc.cancel_booking(tid, d["_id"])
        bookings.read_item = orig_read
        assert set(claims._data[str(tid)]) == before
        assert bookings._data[str(tid)][str(d["_id"])]["status"] == "confirmed"

    asyncio.run(run())


@settings(max_examples=100, deadline=None)
@given(iv=intervals)
def test_concurrent_double_cancel_exactly_one_succeeds(iv):
    async def run():
        svc, bookings, claims = _setup()
        tid, rid = ObjectId(), ObjectId()
        d = await _create(svc, tid, rid, iv)
        res = await asyncio.gather(
            svc.cancel_booking(tid, d["_id"]), svc.cancel_booking(tid, d["_id"]),
            return_exceptions=True,
        )
        assert sum(isinstance(r, dict) for r in res) == 1
        assert sum(isinstance(r, AlreadyCancelled) for r in res) == 1
        assert _claim_count(claims, tid) == 0

    asyncio.run(run())
