"""Property tests for the confirm hook and the remind endpoint.

Feature: booking-email-order-counter
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

import app.repo.booking_service as bs
from app.auth.dependencies import AdminContext, get_current_admin
from app.auth.jwt_validator import get_validator
from app.db import get_repos
from app.email.notify import drain, register_confirmation_listener
from app.email.sender import set_email_sender
from app.repo.booking_service import (
    BookingNotFound,
    CancelledNotRemindable,
    RemindTooSoon,
)
from app.routers.admin_bookings import router
from tests.conftest import make_repos
from tests.fakes.fake_email import FakeEmailSender
from tests.seed import seed_booking, seed_provider, seed_service_v2, seed_tenant, seed_user

TENANT_A = ObjectId()
TENANT_B = ObjectId()
ADMIN_ID = ObjectId()
START = datetime(2030, 1, 7, 9, 0, tzinfo=timezone.utc)
SKIP = {"_etag", "_ts", "_rid", "_self", "_attachments"}

PBT = settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)


@pytest.fixture(autouse=True)
def _restore_globals():
    listeners = list(bs._confirmed_listeners)
    yield
    bs._confirmed_listeners[:] = listeners
    set_email_sender(None)


async def _world(repos, status="pending", last=None):
    await seed_tenant(repos, "a", "UTC", tenant_id=TENANT_A, name="Alpha")
    await seed_tenant(repos, "b", "UTC", tenant_id=TENANT_B, name="Beta")
    await seed_user(repos, TENANT_A, "admin@example.com")
    pid = await seed_provider(repos, TENANT_A, name="Pat", contact_email="pat@example.com")
    sid = await seed_service_v2(repos, TENANT_A, pid, name="Consultation")
    fields = {
        "provider_id": pid,
        "customer_email": "cust@example.com",
        "status": status,
        "duration_minutes": 30,
        "schema_version": 2,
    }
    if last is not None:
        fields["last_reminded_at"] = last
    bid = await seed_booking(
        repos, TENANT_A, sid, pid, START, START + timedelta(minutes=30), **fields
    )
    pb = await seed_provider(repos, TENANT_B, name="Bo")
    sb = await seed_service_v2(repos, TENANT_B, pb, name="Other")
    foreign = await seed_booking(
        repos, TENANT_B, sb, pb, START, START + timedelta(minutes=30), provider_id=pb,
        status="pending",
    )
    return bid, foreign


async def _stored(repos, tenant, bid):
    return await repos.scoped("bookings", tenant).get(bid)


def _core(doc):
    return {k: v for k, v in doc.items() if k not in SKIP}


def _app(repos):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT_A, ADMIN_ID, "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return app


def _client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


# --- Property 12 -------------------------------------------------------------


@PBT
@given(n_ok=st.integers(0, 3), n_bad=st.integers(0, 3))
def test_property_12_listeners_called_once_and_errors_tolerated(n_ok, n_bad):
    """Feature: booking-email-order-counter, Property 12: Confirmation hook is the confirm trigger

    **Validates: Requirements 4.2, 4.6**
    """

    async def run():
        repos = make_repos()
        bid, _ = await _world(repos, "pending")
        calls: list[tuple[int, dict]] = []
        saved = list(bs._confirmed_listeners)
        try:
            bs._confirmed_listeners[:] = []
            order = [("bad", i) for i in range(n_bad)] + [("ok", i) for i in range(n_ok)]
            for kind, i in order:
                def mk(kind=kind, i=i):
                    def l(b):
                        calls.append((i, b))
                        if kind == "bad":
                            raise RuntimeError("boom")
                    return l
                bs._confirmed_listeners.append(mk())
            result = await repos.booking_service.confirm_booking(TENANT_A, bid, ADMIN_ID)
        finally:
            bs._confirmed_listeners[:] = saved
        assert result["status"] == "confirmed"
        assert len(calls) == n_ok + n_bad  # each listener exactly once
        for _, b in calls:
            assert b["_id"] == bid and b["status"] == "confirmed"
        stored = await _stored(repos, TENANT_A, bid)
        assert stored["status"] == "confirmed"

    asyncio.run(run())


def test_property_12_registered_listener_sends_confirmed_emails():
    """Feature: booking-email-order-counter, Property 12: Confirmation hook is the confirm trigger

    **Validates: Requirements 4.2**
    """

    async def run():
        repos = make_repos()
        bid, _ = await _world(repos, "pending")
        sender = FakeEmailSender()
        set_email_sender(sender)
        unregister = register_confirmation_listener(repos)
        try:
            await repos.booking_service.confirm_booking(TENANT_A, bid, ADMIN_ID)
            await drain()
        finally:
            unregister()
        tos = {m.to for m in sender.sent}
        assert {"cust@example.com", "pat@example.com", "admin@example.com"} <= tos
        assert all("onfirmed" in m.text for m in sender.sent)

    asyncio.run(run())


# --- Property 13 -------------------------------------------------------------


@PBT
@given(
    status=st.sampled_from(["pending", "confirmed", "cancelled"]),
    ago=st.one_of(st.none(), st.integers(0, 300)),
)
def test_property_13_service_rule(status, ago):
    """Feature: booking-email-order-counter, Property 13: Remind accepts or rejects by state and interval

    **Validates: Requirements 5.1, 5.2, 5.4, 5.5, 5.7, 5.9**
    """

    async def run():
        repos = make_repos()
        now = datetime(2031, 5, 5, 12, 0, 0, 123456, tzinfo=timezone.utc)
        last = None if ago is None else now - timedelta(seconds=ago)
        bid, _ = await _world(repos, status, last)
        before = await _stored(repos, TENANT_A, bid)
        svc = repos.booking_service
        if status == "cancelled":
            with pytest.raises(CancelledNotRemindable):
                await svc.mark_reminded(TENANT_A, bid, now)
        elif ago is not None and ago < 60:
            with pytest.raises(RemindTooSoon):
                await svc.mark_reminded(TENANT_A, bid, now)
        else:
            res = await svc.mark_reminded(TENANT_A, bid, now)
            assert res["last_reminded_at"] == now
            after = await _stored(repos, TENANT_A, bid)
            assert after["last_reminded_at"] == now
            b, a = _core(before), _core(after)
            b.pop("last_reminded_at", None)
            a.pop("last_reminded_at", None)
            assert a == b
            return
        assert _core(await _stored(repos, TENANT_A, bid)) == _core(before)

    asyncio.run(run())


@PBT
@given(
    status=st.sampled_from(["pending", "confirmed", "cancelled"]),
    ago=st.one_of(st.none(), st.integers(0, 30), st.integers(120, 600)),
)
def test_property_13_route_codes_and_emails(status, ago):
    """Feature: booking-email-order-counter, Property 13: Remind accepts or rejects by state and interval

    **Validates: Requirements 5.1, 5.2, 5.4, 5.5, 5.7, 5.9**
    """

    async def run():
        repos = make_repos()
        t0 = datetime.now(timezone.utc)
        last = None if ago is None else t0 - timedelta(seconds=ago)
        bid, _ = await _world(repos, status, last)
        before = await _stored(repos, TENANT_A, bid)
        sender = FakeEmailSender()
        set_email_sender(sender)
        async with _client(_app(repos)) as c:
            resp = await c.post(f"/api/admin/bookings/{bid}/remind")
        await drain()
        after = await _stored(repos, TENANT_A, bid)
        if status == "cancelled":
            assert resp.status_code == 409
            assert resp.json()["detail"] == "Cancelled bookings cannot be reminded"
        elif ago is not None and ago <= 30:
            assert resp.status_code == 429
            assert resp.json()["detail"] == "A reminder was sent recently. Try again in a minute."
        else:
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["sent"] is True
            stamp = datetime.fromisoformat(body["last_reminded_at"])
            assert stamp.utcoffset() == timedelta(0)
            assert t0 <= stamp <= datetime.now(timezone.utc)
            assert after["last_reminded_at"] == stamp
            b, a = _core(before), _core(after)
            # A reminder for an old booking without a token also stores the token hash
            # and expiry (manage-booking-emails Requirement 13.2).
            for key in ("last_reminded_at", "manage_token_hash", "manage_expires_at"):
                b.pop(key, None)
                a.pop(key, None)
            assert a == b
            assert len(after.get("manage_token_hash") or "") == 64
            assert {m.to for m in sender.sent} >= {"cust@example.com", "pat@example.com"}
            return
        assert sender.attempts == []
        assert _core(after) == _core(before)

    asyncio.run(run())


@PBT
@given(kind=st.sampled_from(["unknown", "invalid", "foreign"]), status=st.sampled_from(["pending", "confirmed"]))
def test_property_13_not_found(kind, status):
    """Feature: booking-email-order-counter, Property 13: Remind accepts or rejects by state and interval

    **Validates: Requirements 5.3, 5.7**
    """

    async def run():
        repos = make_repos()
        bid, foreign = await _world(repos, status)
        target = {"unknown": str(ObjectId()), "invalid": "not-an-id", "foreign": str(foreign)}[kind]
        before = await _stored(repos, TENANT_B, foreign)
        sender = FakeEmailSender()
        set_email_sender(sender)
        async with _client(_app(repos)) as c:
            resp = await c.post(f"/api/admin/bookings/{target}/remind")
        await drain()
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Booking not found"
        assert sender.attempts == []
        assert _core(await _stored(repos, TENANT_B, foreign)) == _core(before)

    asyncio.run(run())


# --- Property 14 -------------------------------------------------------------


@PBT
@given(n=st.integers(2, 8), status=st.sampled_from(["pending", "confirmed"]))
def test_property_14_service_concurrent_reminds(n, status):
    """Feature: booking-email-order-counter, Property 14: Concurrent reminds accept exactly one

    **Validates: Requirements 5.6**
    """

    async def run():
        repos = make_repos()
        bid, _ = await _world(repos, status)
        now = datetime.now(timezone.utc)
        res = await asyncio.gather(
            *[repos.booking_service.mark_reminded(TENANT_A, bid, now) for _ in range(n)],
            return_exceptions=True,
        )
        ok = [r for r in res if isinstance(r, dict)]
        bad = [r for r in res if isinstance(r, RemindTooSoon)]
        assert len(ok) == 1 and len(bad) == n - 1

    asyncio.run(run())


@PBT
@given(n=st.integers(2, 6))
def test_property_14_route_concurrent_reminds(n):
    """Feature: booking-email-order-counter, Property 14: Concurrent reminds accept exactly one

    **Validates: Requirements 5.6**
    """

    async def run():
        repos = make_repos()
        bid, _ = await _world(repos, "pending")
        sender = FakeEmailSender()
        set_email_sender(sender)
        async with _client(_app(repos)) as c:
            rs = await asyncio.gather(*[c.post(f"/api/admin/bookings/{bid}/remind") for _ in range(n)])
        await drain()
        codes = sorted(r.status_code for r in rs)
        assert codes == [200] + [429] * (n - 1)
        per_addr = [m.to for m in sender.sent]
        assert per_addr.count("cust@example.com") == 1

    asyncio.run(run())


# --- Examples ----------------------------------------------------------------


@pytest.fixture
def env():
    repos = make_repos()
    bid, foreign = asyncio.run(_world(repos, "pending"))
    app = _app(repos)
    return repos, TestClient(app), bid, foreign, app


def test_remind_200_body(env):
    repos, client, bid, _, _ = env
    resp = client.post(f"/api/admin/bookings/{bid}/remind")
    assert resp.status_code == 200
    body = resp.json()
    assert body["sent"] is True
    assert datetime.fromisoformat(body["last_reminded_at"]).utcoffset() == timedelta(0)


def test_remind_second_call_429(env):
    _, client, bid, _, _ = env
    assert client.post(f"/api/admin/bookings/{bid}/remind").status_code == 200
    resp = client.post(f"/api/admin/bookings/{bid}/remind")
    assert resp.status_code == 429


@pytest.mark.parametrize("bad", [str(ObjectId()), "not-an-object-id"])
def test_remind_404_unknown_or_invalid(env, bad):
    _, client, _, _, _ = env
    resp = client.post(f"/api/admin/bookings/{bad}/remind")
    assert resp.status_code == 404 and resp.json()["detail"] == "Booking not found"


def test_remind_404_other_tenant(env):
    _, client, _, foreign, _ = env
    resp = client.post(f"/api/admin/bookings/{foreign}/remind")
    assert resp.status_code == 404


def test_remind_409_cancelled():
    repos = make_repos()
    bid, _ = asyncio.run(_world(repos, "cancelled"))
    resp = TestClient(_app(repos)).post(f"/api/admin/bookings/{bid}/remind")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Cancelled bookings cannot be reminded"


def test_remind_requires_auth(env):
    repos, _, bid, _, app = env
    del app.dependency_overrides[get_current_admin]
    app.dependency_overrides[get_validator] = lambda: object()
    client = TestClient(app)
    resp = client.post(f"/api/admin/bookings/{bid}/remind")
    assert resp.status_code in (401, 403)
    other = client.post(f"/api/admin/bookings/{bid}/cancel")
    assert (resp.status_code, resp.json()) == (other.status_code, other.json())
    stored = asyncio.run(_stored(repos, TENANT_A, bid))
    assert "last_reminded_at" not in stored
