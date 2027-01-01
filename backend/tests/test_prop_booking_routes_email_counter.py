"""Booking routes: email independence, counter, and email triggers.

Feature: booking-email-order-counter
Property 11: Booking responses are independent of email outcome
Property 19: Counter increments once per accepted booking only
Property 20: Counter failure does not fail the booking
**Validates: Requirements 1.6, 4.1, 4.3, 4.4, 4.5, 9.2, 9.3, 9.4, 9.5, 9.12**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal

import httpx
from bson import ObjectId
from fastapi import FastAPI
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.email.notify import drain, register_confirmation_listener
from app.email.sender import set_email_sender
from app.ratelimit import rate_limit
from app.routers import admin_bookings, public
from tests.conftest import make_repos
from tests.fakes.fake_email import FakeEmailSender
from tests.seed import seed_provider, seed_service_v2, seed_tenant, seed_user

SLUG = "acme"
DATE = "2035-06-12"
BASE = datetime.fromisoformat(f"{DATE}T09:00:00+00:00")
PROFILE = settings(
    max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)


class Env:
    """Fresh repos, one tenant/provider/service and an ASGI app with both routers."""

    def __init__(self) -> None:
        self.repos = make_repos()

    async def setup(
        self, *, buffer: int = 0, booking_count=None, booking_type: str = "free",
        contact_email: str | None = "prov@example.com",
    ) -> "Env":
        r = self.repos
        weekly = [{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)]
        self.tenant_id = await seed_tenant(r, SLUG, name="Acme")
        await seed_user(r, self.tenant_id, "admin@example.com")
        extra: dict = {}
        if booking_count is not None:
            extra["booking_count"] = booking_count
        if contact_email:
            extra["contact_email"] = contact_email
        self.provider_id = await seed_provider(
            r, self.tenant_id, name="Pat", weekly_hours=weekly, buffer_minutes=buffer, **extra
        )
        svc_extra: dict = {}
        if booking_type == "prepay":
            svc_extra = {"booking_type": "prepay", "payment_url": "https://pay.example/x"}
        self.service_id = await seed_service_v2(
            r, self.tenant_id, self.provider_id, name="Svc", description="d",
            session_type="in_person", meeting_link=None, location="Room 1",
            duration_prices=[
                {"duration_minutes": d, "price": Decimal("10")} for d in (15, 30, 45, 60)
            ],
            **svc_extra,
        )
        app = FastAPI()
        app.include_router(public.router)
        app.include_router(admin_bookings.router)
        app.dependency_overrides[get_repos] = lambda: r
        app.dependency_overrides[rate_limit] = lambda: None
        app.dependency_overrides[get_current_admin] = lambda: AdminContext(
            self.tenant_id, ObjectId(), "admin"
        )
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        )
        return self

    def body(self, offset: int, duration: int = 30, i: int = 0) -> dict:
        return {
            "provider_id": str(self.provider_id),
            "service_id": str(self.service_id),
            "start_datetime": (BASE + timedelta(minutes=offset)).isoformat(),
            "duration": duration,
            "customer_name": f"Customer {i}",
            "customer_email": f"c{i}@example.com",
            "customer_phone": "555-0100",
        }

    async def book(self, offset: int, duration: int = 30, i: int = 0):
        return await self.client.post(
            f"/api/public/tenants/{SLUG}/bookings", json=self.body(offset, duration, i)
        )

    async def counter(self):
        doc = await self.repos.scoped("services", self.tenant_id, "provider").get(
            self.provider_id
        )
        return doc.get("booking_count")

    async def close(self) -> None:
        await self.client.aclose()


def _normalize(body: dict) -> dict:
    return {k: v for k, v in body.items() if k not in ("id", "provider_id", "service_id", "manage_token", "manage_url", "booking_ref", "calendar_links")}


# ---------------------------------------------------------------- Property 11

class _OrderCheckingSender(FakeEmailSender):
    """Records whether the booking existed in storage at send time."""

    def __init__(self, env: Env, **kw) -> None:
        super().__init__(**kw)
        self.env = env
        self.existed: list[bool] = []

    async def send(self, message):
        from app.tenancy.repository import Cond

        stored = await self.env.repos.scoped("bookings", self.env.tenant_id).list(
            [Cond("status", "IN", ["confirmed", "pending"])]
        )
        self.existed.append(len(stored) >= 1)
        await super().send(message)


async def _p11(offset: int, duration: int, booking_type: str) -> None:
    results = []
    for mode in ("ok", "fail"):
        env = await Env().setup(booking_type=booking_type)
        fail_for = (
            {"c0@example.com", "prov@example.com", "admin@example.com"}
            if mode == "fail" else set()
        )
        sender = _OrderCheckingSender(env, fail_for=fail_for)
        set_email_sender(sender)
        try:
            resp = await env.book(offset, duration)
            await drain()
            assert resp.status_code == 201, resp.text
            assert len(sender.attempts) == 3  # customer, provider, admin
            assert all(sender.existed)
            n = len(sender.attempts)
            # rejected: same slot again -> 409, no extra emails
            again = await env.book(offset, duration, i=1)
            await drain()
            assert again.status_code == 409
            # rejected: invalid duration -> 422, no extra emails
            bad = await env.book(offset, 7, i=2)
            await drain()
            assert bad.status_code == 422
            assert len(sender.attempts) == n
            results.append((resp.status_code, _normalize(resp.json())))
        finally:
            set_email_sender(None)
            await env.close()
    assert results[0] == results[1]


@PROFILE
@given(
    offset=st.integers(0, 12).map(lambda i: i * 15),
    duration=st.sampled_from([15, 30, 45, 60]),
    booking_type=st.sampled_from(["free", "prepay"]),
)
def test_property_11_response_independent_of_email_outcome(offset, duration, booking_type):
    """Feature: booking-email-order-counter, Property 11: Booking responses are independent of email outcome"""
    asyncio.run(_p11(offset, duration, booking_type))


# ---------------------------------------------------------------- Property 19

async def _p19(start_count, attempts, ops_extra) -> None:
    env = await Env().setup(booking_count=start_count)
    set_email_sender(FakeEmailSender())
    try:
        accepted = 0
        booked_ids: list[str] = []
        for i, (offset, duration) in enumerate(attempts):
            resp = await env.book(offset, duration, i)
            assert resp.status_code in (201, 409), resp.text
            if resp.status_code == 201:
                accepted += 1
                booked_ids.append(resp.json()["id"])
        # rejected invalid request leaves counter untouched
        bad = await env.book(0, 7, 99)
        assert bad.status_code == 422
        for op in ops_extra:
            if not booked_ids:
                break
            bid = booked_ids[0]
            if op == "cancel":
                await env.client.post(f"/api/admin/bookings/{bid}/cancel")
            elif op == "remind":
                await env.client.post(f"/api/admin/bookings/{bid}/remind")
            elif op == "confirm":
                await env.client.post(f"/api/admin/bookings/{bid}/confirm")
        await drain()
        assert (await env.counter() or 0) == (start_count or 0) + accepted
    finally:
        set_email_sender(None)
        await env.close()


@PROFILE
@given(
    start_count=st.one_of(st.none(), st.integers(0, 1000)),
    attempts=st.lists(
        st.tuples(st.integers(0, 8).map(lambda i: i * 15), st.sampled_from([15, 30, 45, 60])),
        min_size=1, max_size=5,
    ),
    ops_extra=st.lists(st.sampled_from(["cancel", "remind", "confirm"]), max_size=3),
)
def test_property_19_counter_increments_once_per_accepted_booking(
    start_count, attempts, ops_extra
):
    """Feature: booking-email-order-counter, Property 19: Counter increments once per accepted booking only"""
    asyncio.run(_p19(start_count, attempts, ops_extra))


# ---------------------------------------------------------------- Property 20

async def _p20(offset, duration, exc_kind, monkeypatch_target) -> None:
    env = await Env().setup()
    set_email_sender(FakeEmailSender())
    original = public.increment_booking_count

    async def boom(*a, **k):
        raise {"runtime": RuntimeError, "value": ValueError, "os": OSError}[exc_kind]("boom")

    public.increment_booking_count = boom
    try:
        resp = await env.book(offset, duration)
        await drain()
        assert resp.status_code == 201, resp.text
        from app.tenancy.repository import Cond

        stored = await env.repos.scoped("bookings", env.tenant_id).list(
            [Cond("status", "IN", ["confirmed", "pending"])]
        )
        assert [str(b["_id"]) for b in stored] == [resp.json()["id"]]
        assert await env.counter() is None
    finally:
        public.increment_booking_count = original
        set_email_sender(None)
        await env.close()


@PROFILE
@given(
    offset=st.integers(0, 12).map(lambda i: i * 15),
    duration=st.sampled_from([15, 30, 45, 60]),
    exc_kind=st.sampled_from(["runtime", "value", "os"]),
)
def test_property_20_counter_failure_does_not_fail_booking(offset, duration, exc_kind):
    """Feature: booking-email-order-counter, Property 20: Counter failure does not fail the booking"""
    asyncio.run(_p20(offset, duration, exc_kind, None))


# ------------------------------------------------------------ example tests

def test_cancel_sends_cancelled_emails_to_all_parties():
    async def run():
        env = await Env().setup()
        sender = FakeEmailSender()
        set_email_sender(sender)
        try:
            resp = await env.book(0)
            await drain()
            sender.sent.clear()
            sender.attempts.clear()
            c = await env.client.post(f"/api/admin/bookings/{resp.json()['id']}/cancel")
            await drain()
            assert c.status_code == 200
            assert {m.to for m in sender.sent} == {
                "c0@example.com", "prov@example.com", "admin@example.com",
            }
            assert all("cancel" in m.text.lower() for m in sender.sent)
            # already cancelled -> 409, no further email
            n = len(sender.attempts)
            c2 = await env.client.post(f"/api/admin/bookings/{resp.json()['id']}/cancel")
            await drain()
            assert c2.status_code == 409 and len(sender.attempts) == n
            # unknown id -> 404, no email
            c3 = await env.client.post(f"/api/admin/bookings/{ObjectId()}/cancel")
            await drain()
            assert c3.status_code == 404 and len(sender.attempts) == n
        finally:
            set_email_sender(None)
            await env.close()

    asyncio.run(run())


def test_confirm_sends_confirmed_emails_and_rejections_send_none():
    async def run():
        env = await Env().setup(booking_type="prepay")
        sender = FakeEmailSender()
        set_email_sender(sender)
        unregister = register_confirmation_listener(env.repos)
        try:
            resp = await env.book(0)
            await drain()
            assert resp.json()["status"] == "pending"
            created_msgs = {m.to for m in sender.sent}
            assert created_msgs == {"c0@example.com", "prov@example.com", "admin@example.com"}
            sender.sent.clear()
            sender.attempts.clear()

            bid = resp.json()["id"]
            ok = await env.client.post(f"/api/admin/bookings/{bid}/confirm")
            await drain()
            assert ok.status_code == 200
            assert {m.to for m in sender.sent} == created_msgs
            assert all("confirmed" in m.text.lower() for m in sender.sent)

            n = len(sender.attempts)
            again = await env.client.post(f"/api/admin/bookings/{bid}/confirm")
            missing = await env.client.post(f"/api/admin/bookings/{ObjectId()}/confirm")
            await drain()
            assert again.status_code == 409 and missing.status_code == 404
            assert len(sender.attempts) == n
        finally:
            unregister()
            set_email_sender(None)
            await env.close()

    asyncio.run(run())
