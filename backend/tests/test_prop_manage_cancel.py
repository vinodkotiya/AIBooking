"""Manage cancel: claims released, cutoff and idempotence rules.

Feature: manage-booking-emails
Property 16: Cancel releases claims
**Validates: Requirements 10.1, 10.2, 10.3, 10.4, 10.5**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import httpx
from azure.cosmos.exceptions import CosmosAccessConditionFailedError
from fastapi import FastAPI
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from app.email.notify import drain
from app.email.sender import set_email_sender
from app.ratelimit import manage_rate_limit, rate_limit
from app.routers import manage, public
from tests.fakes.fake_email import FakeEmailSender
from tests.test_prop_booking_routes_email_counter import BASE, SLUG, Env

PROFILE = settings(
    max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)


class MEnv(Env):
    async def setup(self, **kw) -> "MEnv":
        await super().setup(**kw)
        app = FastAPI()
        app.include_router(public.router)
        app.include_router(manage.router)
        app.dependency_overrides[get_repos] = lambda: self.repos
        app.dependency_overrides[rate_limit] = lambda: None
        app.dependency_overrides[manage_rate_limit] = lambda: None
        await self.client.aclose()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        )
        return self

    def claims(self) -> int:
        return sum(len(v) for v in self.repos.slot_claims._data.values())

    async def set_cutoff(self, hours: int) -> None:
        tid = str(self.tenant_id)
        item = await self.repos.tenants.read_item(tid, tid)
        item["cancellation_cutoff_hours"] = hours
        await self.repos.tenants.replace_item(tid, item)

    async def booking_status(self, booking_id: str) -> str:
        item = await self.repos.bookings.read_item(booking_id, str(self.tenant_id))
        return item["status"]


def _start(offset: int) -> datetime:
    return BASE + timedelta(minutes=offset)


async def _run(offset: int, duration: int, cutoff: int, buffer: int, mode: str) -> None:
    env = await MEnv().setup(buffer=buffer)
    sender = FakeEmailSender()
    set_email_sender(sender)
    real_now = manage.utc_now
    try:
        await env.set_cutoff(cutoff)
        resp = await env.book(offset, duration)
        assert resp.status_code == 201, resp.text
        bid, token = resp.json()["id"], resp.json()["manage_token"]
        await drain()
        sender.sent.clear()
        before = env.claims()
        assert before > 0
        url = f"/api/public/manage/{token}/cancel"
        start = _start(offset)

        if mode == "ok":
            r = await env.client.post(url)
            await drain()
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "cancelled"
            assert await env.booking_status(bid) == "cancelled"
            assert env.claims() == 0
            assert {m.to for m in sender.sent} == {
                "c0@example.com", "prov@example.com", "admin@example.com",
            }
            # second cancel -> 409
            r2 = await env.client.post(url)
            assert r2.status_code == 409
            assert r2.json()["detail"] == "Booking is already cancelled"
            # slot is bookable again
            again = await env.book(offset, duration, i=1)
            assert again.status_code == 201, again.text
        else:
            if mode == "cutoff":
                now = start - timedelta(hours=cutoff) + timedelta(seconds=1)
            else:  # past
                now = start + timedelta(minutes=1)
            manage.utc_now = lambda: now
            r = await env.client.post(url)
            await drain()
            assert r.status_code == 409, r.text
            assert await env.booking_status(bid) == "confirmed"
            assert env.claims() == before
            assert sender.sent == []
    finally:
        manage.utc_now = real_now
        set_email_sender(None)
        await env.close()


@PROFILE
@given(
    offset=st.integers(0, 12).map(lambda i: i * 15),
    duration=st.sampled_from([15, 30, 45, 60]),
    cutoff=st.integers(0, 720),
    buffer=st.sampled_from([0, 15]),
    mode=st.sampled_from(["ok", "cutoff", "past"]),
)
def test_property_16_cancel_releases_claims(offset, duration, cutoff, buffer, mode):
    """Feature: manage-booking-emails, Property 16: Cancel releases claims"""
    asyncio.run(_run(offset, duration, cutoff, buffer, mode))


def test_cancel_retries_after_etag_conflict():
    async def run():
        env = await MEnv().setup()
        sender = FakeEmailSender()
        set_email_sender(sender)
        try:
            resp = await env.book(0)
            bid, token = resp.json()["id"], resp.json()["manage_token"]
            await drain()
            sender.sent.clear()
            env.repos.bookings.fail_on(
                "replace_item", 1,
                CosmosAccessConditionFailedError(status_code=412, message="stale"),
            )
            r = await env.client.post(f"/api/public/manage/{token}/cancel")
            await drain()
            assert r.status_code == 200, r.text
            assert await env.booking_status(bid) == "cancelled"
            assert env.claims() == 0
            assert len(sender.sent) == 3
        finally:
            set_email_sender(None)
            await env.close()

    asyncio.run(run())


def test_cancel_conflict_twice_returns_409():
    async def run():
        env = await MEnv().setup()
        set_email_sender(FakeEmailSender())
        try:
            resp = await env.book(0)
            bid, token = resp.json()["id"], resp.json()["manage_token"]
            for n in (1, 2):
                env.repos.bookings.fail_on(
                    "replace_item", n,
                    CosmosAccessConditionFailedError(status_code=412, message="stale"),
                )
            r = await env.client.post(f"/api/public/manage/{token}/cancel")
            assert r.status_code == 409
            assert await env.booking_status(bid) == "confirmed"
            assert env.claims() > 0
        finally:
            set_email_sender(None)
            await env.close()

    asyncio.run(run())
