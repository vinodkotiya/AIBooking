from datetime import datetime, timedelta, timezone

import pytest
from azure.cosmos.exceptions import CosmosAccessConditionFailedError
from bson import ObjectId

import app.repo.booking_service as bs
from app.repo.booking_service import (
    AlreadyConfirmed,
    BookingNotFound,
    BookingService,
    CancelledNotConfirmable,
)
from tests.fakes.fake_container import make_fake_container

T0 = datetime(2025, 3, 4, 10, 0, tzinfo=timezone.utc)
NOW = datetime(2025, 3, 1, tzinfo=timezone.utc)


def setup():
    bookings = make_fake_container("bookings")
    claims = make_fake_container("slot_claims")
    return BookingService(bookings, claims), bookings, claims


async def make(svc, tid, status="pending"):
    end = T0 + timedelta(minutes=30)
    d = {
        "_id": ObjectId(), "tenant_id": tid, "service_id": ObjectId(), "resource_id": ObjectId(),
        "customer_name": "A", "customer_email": "a@b.c",
        "start_datetime": T0, "end_datetime": end, "buffer_end_datetime": end,
        "status": status, "created_at": NOW,
    }
    return await svc.create_booking(tid, d["resource_id"], d, T0, end, NOW)


async def test_confirm_success_calls_hook_and_keeps_claims(monkeypatch):
    svc, bookings, claims = setup()
    tid, admin = ObjectId(), ObjectId()
    d = await make(svc, tid)
    calls = []
    monkeypatch.setattr(bs, "on_booking_confirmed", lambda b: calls.append(b))
    out = await svc.confirm_booking(tid, d["_id"], admin)
    assert out["status"] == "confirmed" and out["confirmed_by"] == admin
    assert out["confirmed_at"].utcoffset() == timedelta(0)
    assert out["customer_name"] == "A"
    assert len(calls) == 1
    assert claims._data[str(tid)]


async def test_confirm_rejections():
    svc, bookings, _ = setup()
    tid, admin = ObjectId(), ObjectId()
    c = await make(svc, tid, "confirmed")
    x = await make(svc, tid, "cancelled")
    with pytest.raises(AlreadyConfirmed):
        await svc.confirm_booking(tid, c["_id"], admin)
    with pytest.raises(CancelledNotConfirmable):
        await svc.confirm_booking(tid, x["_id"], admin)
    with pytest.raises(BookingNotFound):
        await svc.confirm_booking(tid, ObjectId(), admin)
    with pytest.raises(BookingNotFound):  # other tenant
        await svc.confirm_booking(ObjectId(), c["_id"], admin)


async def test_hook_failure_tolerated(monkeypatch):
    svc, _, _ = setup()
    tid = ObjectId()
    d = await make(svc, tid)

    def boom(_):
        raise RuntimeError("x")

    monkeypatch.setattr(bs, "on_booking_confirmed", boom)
    out = await svc.confirm_booking(tid, d["_id"], ObjectId())
    assert out["status"] == "confirmed"


async def test_precondition_failure_reports_current_status():
    svc, bookings, _ = setup()
    tid = ObjectId()
    d = await make(svc, tid)
    orig = bookings.read_item
    state = {"n": 0}

    async def read(i, pk, **kw):
        r = await orig(i, pk, **kw)
        state["n"] += 1
        if state["n"] == 1:  # concurrent cancel lands after first read
            await svc.cancel_booking(tid, d["_id"])
        return r

    bookings.read_item = read
    with pytest.raises(CancelledNotConfirmable):
        await svc.confirm_booking(tid, d["_id"], ObjectId())
