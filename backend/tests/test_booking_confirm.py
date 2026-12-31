"""Unit tests for POST /api/admin/bookings/{id}/confirm.

Feature: admin-confirm-booking
**Validates: Requirements 1.1-1.6, 2.1-2.6, 3.3**
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone

import pytest
from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.repo.booking_service as bs
from app.auth.dependencies import AdminContext, get_current_admin
from app.auth.jwt_validator import get_validator
from app.db import get_repos
from app.routers.admin_bookings import router
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_provider, seed_service_v2, seed_tenant

TENANT_A = ObjectId()
TENANT_B = ObjectId()
ADMIN_ID = ObjectId()
NOW = datetime(2029, 1, 1, tzinfo=timezone.utc)
START = datetime(2030, 1, 7, 9, 0, tzinfo=timezone.utc)
DURATION = 30
WEEKLY = [{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)]


async def _seed_tenant_data(repos, tenant_id, slug):
    await seed_tenant(repos, slug, "UTC", tenant_id=tenant_id, name=slug.upper())
    pid = await seed_provider(repos, tenant_id, name="Pat", buffer_minutes=0, weekly_hours=WEEKLY)
    sid = await seed_service_v2(repos, tenant_id, pid, name="Consultation")
    return pid, sid


async def _make_booking(repos, tenant_id, pid, sid, status, offset=0):
    """Create a booking through BookingService so its slot claims exist."""
    start = START + timedelta(minutes=offset)
    end = start + timedelta(minutes=DURATION)
    doc = {
        "_id": ObjectId(),
        "service_id": sid,
        "provider_id": pid,
        "resource_id": pid,
        "schema_version": 2,
        "customer_name": "Cust",
        "customer_email": "c@example.com",
        "start_datetime": start,
        "end_datetime": end,
        "buffer_end_datetime": end,
        "duration_minutes": DURATION,
        "status": status,
        "created_at": NOW,
    }
    created = await repos.booking_service.create_booking(tenant_id, pid, doc, start, end, NOW)
    return created["_id"]


@pytest.fixture
def env():
    repos = make_repos()

    async def seed():
        pa, sa = await _seed_tenant_data(repos, TENANT_A, "a")
        pb, sb = await _seed_tenant_data(repos, TENANT_B, "b")
        ids = {
            "pending": await _make_booking(repos, TENANT_A, pa, sa, "pending", 0),
            "confirmed": await _make_booking(repos, TENANT_A, pa, sa, "confirmed", 60),
            "cancelled": await _make_booking(repos, TENANT_A, pa, sa, "cancelled", 120),
            "foreign": await _make_booking(repos, TENANT_B, pb, sb, "pending", 0),
        }
        return ids

    ids = asyncio.run(seed())
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT_A, ADMIN_ID, "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return repos, TestClient(app), ids, app


def _stored(repos, tenant_id, bid):
    return asyncio.run(repos.scoped("bookings", tenant_id).get(bid))


def _claim_count(repos, tenant_id):
    return len(repos.slot_claims._data.get(str(tenant_id), {}))


def test_confirm_success(env, monkeypatch):
    repos, client, ids, _ = env
    calls = []
    monkeypatch.setattr(bs, "on_booking_confirmed", lambda b: calls.append(b))
    claims_before = _claim_count(repos, TENANT_A)
    before = _stored(repos, TENANT_A, ids["pending"])

    resp = client.post(f"/api/admin/bookings/{ids['pending']}/confirm")

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"] == str(ids["pending"])
    assert body["status"] == "confirmed"
    assert body["customer_name"] == "Cust"
    assert body["service_name"] == "Consultation"
    assert body["provider_name"] == "Pat"

    after = _stored(repos, TENANT_A, ids["pending"])
    assert after["status"] == "confirmed"
    assert after["confirmed_by"] == ADMIN_ID
    delta = datetime.now(timezone.utc) - after["confirmed_at"]
    assert after["confirmed_at"].utcoffset() == timedelta(0)
    assert timedelta(0) <= delta < timedelta(minutes=1)
    # Other fields are unchanged.
    skip = {"status", "confirmed_at", "confirmed_by", "_etag", "_ts", "_rid", "_self", "_attachments"}
    assert {k: v for k, v in after.items() if k not in skip} == {
        k: v for k, v in before.items() if k not in skip
    }

    # Hook called once with the confirmed booking; claims kept.
    assert len(calls) == 1
    assert calls[0]["_id"] == ids["pending"] and calls[0]["status"] == "confirmed"
    assert _claim_count(repos, TENANT_A) == claims_before > 0


@pytest.mark.parametrize("bad_id", [str(ObjectId()), "not-an-object-id"])
def test_confirm_unknown_or_invalid_id(env, bad_id):
    _, client, _, _ = env
    resp = client.post(f"/api/admin/bookings/{bad_id}/confirm")
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Booking not found"


def test_confirm_other_tenant(env, monkeypatch):
    repos, client, ids, _ = env
    calls = []
    monkeypatch.setattr(bs, "on_booking_confirmed", lambda b: calls.append(b))
    before = _stored(repos, TENANT_B, ids["foreign"])

    resp = client.post(f"/api/admin/bookings/{ids['foreign']}/confirm")

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Booking not found"
    assert _stored(repos, TENANT_B, ids["foreign"]) == before
    assert calls == []


def test_confirm_already_confirmed(env, monkeypatch):
    repos, client, ids, _ = env
    calls = []
    monkeypatch.setattr(bs, "on_booking_confirmed", lambda b: calls.append(b))
    before = _stored(repos, TENANT_A, ids["confirmed"])

    resp = client.post(f"/api/admin/bookings/{ids['confirmed']}/confirm")

    assert resp.status_code == 409
    assert resp.json()["detail"] == "Booking already confirmed"
    assert _stored(repos, TENANT_A, ids["confirmed"]) == before
    assert calls == []


def test_confirm_cancelled(env, monkeypatch):
    repos, client, ids, _ = env
    calls = []
    monkeypatch.setattr(bs, "on_booking_confirmed", lambda b: calls.append(b))
    before = _stored(repos, TENANT_A, ids["cancelled"])

    resp = client.post(f"/api/admin/bookings/{ids['cancelled']}/confirm")

    assert resp.status_code == 409
    assert resp.json()["detail"] == "Cancelled bookings cannot be confirmed"
    assert _stored(repos, TENANT_A, ids["cancelled"]) == before
    assert calls == []


def test_confirm_requires_auth(env):
    repos, _, ids, app = env
    del app.dependency_overrides[get_current_admin]
    app.dependency_overrides[get_validator] = lambda: object()  # never reached without a token
    client = TestClient(app)

    resp = client.post(f"/api/admin/bookings/{ids['pending']}/confirm")

    assert resp.status_code in (401, 403)
    # Same response as another admin booking endpoint without auth.
    other = client.post(f"/api/admin/bookings/{ids['pending']}/cancel")
    assert (resp.status_code, resp.json()) == (other.status_code, other.json())
    assert _stored(repos, TENANT_A, ids["pending"])["status"] == "pending"


def test_hook_failure_tolerated(env, monkeypatch):
    repos, client, ids, _ = env
    calls = []

    def boom(b):
        calls.append(b)
        raise RuntimeError("email down")

    monkeypatch.setattr(bs, "on_booking_confirmed", boom)

    resp = client.post(f"/api/admin/bookings/{ids['pending']}/confirm")

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "confirmed"
    assert len(calls) == 1
    assert _stored(repos, TENANT_A, ids["pending"])["status"] == "confirmed"


def test_cancel_after_confirm_releases_claims(env):
    repos, client, ids, _ = env
    claims_before = _claim_count(repos, TENANT_A)
    assert client.post(f"/api/admin/bookings/{ids['pending']}/confirm").status_code == 200
    assert _claim_count(repos, TENANT_A) == claims_before

    resp = client.post(f"/api/admin/bookings/{ids['pending']}/cancel")

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "cancelled"
    assert _stored(repos, TENANT_A, ids["pending"])["status"] == "cancelled"
    assert _claim_count(repos, TENANT_A) < claims_before
