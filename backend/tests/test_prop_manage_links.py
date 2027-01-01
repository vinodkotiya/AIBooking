"""Manage-links endpoint: uniform response, matching/content, rate limits.

Feature: manage-booking-emails
Property 20: Manage-links reveals nothing
Property 21: Manage-links matching and content
Property 22: Manage-links rate limit
**Validates: Requirements 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 14.7, 14.8**
"""
from __future__ import annotations

import asyncio
import copy
import re
from datetime import datetime, timedelta, timezone

import httpx
from bson import ObjectId
from fastapi import FastAPI
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from app.email.notify import drain
from app.email.sender import set_email_sender
from app.ratelimit import (
    SlidingWindowRateLimiter,
    get_manage_links_email_limiter,
    get_manage_links_ip_limiter,
    rate_limit,
)
from app.repo.codec import encode_datetime
from app.repo.manage_tokens import ManageTokens
from app.routers import manage_links, public
from tests.fakes.fake_email import FakeEmailSender
from tests.seed import seed_tenant
from tests.test_prop_booking_routes_email_counter import BASE, SLUG, Env

PROFILE = settings(
    max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
TOKEN_IN_TEXT = re.compile(r"/manage/([A-Za-z0-9_-]{43,64})")


class LEnv(Env):
    async def setup(self, **kw) -> "LEnv":
        await super().setup(**kw)
        app = FastAPI()
        app.include_router(public.router)
        app.include_router(manage_links.router)
        app.dependency_overrides[get_repos] = lambda: self.repos
        app.dependency_overrides[rate_limit] = lambda: None
        self.ip_limiter = SlidingWindowRateLimiter(10, 900.0)
        self.email_limiter = SlidingWindowRateLimiter(3, 900.0)
        app.dependency_overrides[get_manage_links_ip_limiter] = lambda: self.ip_limiter
        app.dependency_overrides[get_manage_links_email_limiter] = lambda: self.email_limiter
        await self.client.aclose()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        )
        return self

    async def request(self, email: str, slug: str = SLUG, ip: str | None = None):
        headers = {"x-forwarded-for": ip} if ip else {}
        return await self.client.post(
            f"/api/public/tenants/{slug}/manage-links", json={"email": email}, headers=headers
        )

    async def book_for(self, offset: int, email: str) -> str:
        body = self.body(offset, 30)
        body["customer_email"] = email
        r = await self.client.post(f"/api/public/tenants/{SLUG}/bookings", json=body)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    async def patch(self, booking_id: str, tenant_id=None, **fields) -> None:
        tid = str(tenant_id or self.tenant_id)
        item = await self.repos.bookings.read_item(booking_id, tid)
        item.update(fields)
        await self.repos.bookings.replace_item(booking_id, item)


def _links_mail(sender: FakeEmailSender, to: str):
    return [m for m in sender.sent if m.to == to and "/manage/" in m.text]


local_part = st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ", min_size=1, max_size=8)


# ---------------------------------------------------------------- Property 20

async def _p20(local: str, n_bookings: int) -> None:
    results = []
    for with_bookings in (True, False):
        env = await LEnv().setup()
        sender = FakeEmailSender()
        set_email_sender(sender)
        try:
            email = f"{local}@example.com"
            if with_bookings:
                for i in range(n_bookings):
                    await env.book_for(i * 30, email)
            await drain()
            sender.sent.clear()
            r = await env.request(email)
            await drain()
            results.append((r.status_code, r.json(), dict(r.headers)))
            assert bool(_links_mail(sender, email)) == with_bookings
            assert [m for m in sender.sent if m.to != email] == []
        finally:
            set_email_sender(None)
            await env.close()
    assert results[0] == results[1]
    assert results[0][0] == 202
    assert email in results[0][1]["message"]


@PROFILE
@given(local=local_part, n_bookings=st.integers(1, 3))
def test_property_20_manage_links_reveals_nothing(local, n_bookings):
    """Feature: manage-booking-emails, Property 20: Manage-links reveals nothing"""
    asyncio.run(_p20(local, n_bookings))


# ---------------------------------------------------------------- Property 21

KINDS = ["ok", "pending", "cancelled", "past", "other_email", "other_tenant"]


async def _p21(local: str, kinds: list[str], swap: bool, req_upper: bool) -> None:
    env = await LEnv().setup()
    sender = FakeEmailSender()
    set_email_sender(sender)
    try:
        other_tid = await seed_tenant(env.repos, "other", name="Other")
        target = f"{local}@example.com"
        stored = target.swapcase().replace("@EXAMPLE.COM", "@example.com") if swap else target
        expected: list[tuple[datetime, str]] = []
        past = encode_datetime(datetime.now(timezone.utc) - timedelta(days=2))
        for idx, kind in enumerate(kinds):
            offset = idx * 30
            email = f"zz{local}@example.com" if kind == "other_email" else stored
            bid = await env.book_for(offset, email)
            start = BASE + timedelta(minutes=offset)
            if kind == "pending":
                await env.patch(bid, status="pending")
                expected.append((start, bid))
            elif kind == "cancelled":
                await env.patch(bid, status="cancelled")
            elif kind == "past":
                await env.patch(bid, start_datetime=past, end_datetime=past)
            elif kind == "other_tenant":
                item = await env.repos.bookings.read_item(bid, str(env.tenant_id))
                await env.repos.bookings.delete_item(bid, str(env.tenant_id))
                clone = copy.deepcopy(item)
                clone["tenant_id"] = str(other_tid)
                await env.repos.bookings.create_item(clone)
            elif kind == "ok":
                expected.append((start, bid))
        await drain()
        sender.sent.clear()

        req_email = target.upper() if req_upper else target
        r = await env.request(req_email)
        await drain()
        assert r.status_code == 202

        exp = [b for _, b in sorted(expected)][:10]
        mails = _links_mail(sender, req_email)
        assert len(sender.sent) == len(mails)
        if not exp:
            assert sender.sent == []
            return
        assert len(mails) == 1
        tokens = TOKEN_IN_TEXT.findall(mails[0].text)
        assert len(tokens) == len(exp)
        mt = ManageTokens(env.repos)
        got = []
        now = datetime.now(timezone.utc)
        for t in tokens:
            res = await mt.resolve(t, now)
            assert res is not None
            assert res.tenant_id == str(env.tenant_id)
            got.append(str(res.booking.get("_id", res.booking.get("id"))))
        assert got == exp
    finally:
        set_email_sender(None)
        await env.close()


@PROFILE
@given(
    local=local_part,
    kinds=st.lists(st.sampled_from(KINDS), min_size=0, max_size=14),
    swap=st.booleans(),
    req_upper=st.booleans(),
)
def test_property_21_manage_links_matching_and_content(local, kinds, swap, req_upper):
    """Feature: manage-booking-emails, Property 21: Manage-links matching and content"""
    asyncio.run(_p21(local, kinds, swap, req_upper))


# ---------------------------------------------------------------- Property 22

async def _p22(reqs: list[tuple[int, int, bool]]) -> None:
    env = await LEnv().setup()
    set_email_sender(FakeEmailSender())
    clock = {"t": 1000.0}
    env.ip_limiter = SlidingWindowRateLimiter(10, 900.0, clock=lambda: clock["t"])
    env.email_limiter = SlidingWindowRateLimiter(3, 900.0, clock=lambda: clock["t"])
    try:
        emails = ["a@example.com", "b@example.com", "c@example.com"]
        await env.book_for(0, emails[0])  # only the first address has a booking
        ip_hits: dict[str, int] = {}
        em_hits: dict[str, int] = {}

        async def one(ip_i: int, em_i: int, upper: bool) -> None:
            ip = f"10.0.0.{ip_i}"
            email = emails[em_i]
            r = await env.request(email.upper() if upper else email, ip=ip)
            key = email.lower()
            if ip_hits.get(ip, 0) >= 10:
                expect = 429
            else:
                ip_hits[ip] = ip_hits.get(ip, 0) + 1
                if em_hits.get(key, 0) >= 3:
                    expect = 429
                else:
                    em_hits[key] = em_hits.get(key, 0) + 1
                    expect = 202
            assert r.status_code == expect, (ip, email, r.text)
            if expect == 429:
                assert int(r.headers["retry-after"]) >= 1

        for ip_i, em_i, upper in reqs:
            await one(ip_i, em_i, upper)
        await drain()
        # after the window, requests are accepted again
        clock["t"] += 901.0
        ip_hits.clear()
        em_hits.clear()
        await one(0, 1, False)
    finally:
        set_email_sender(None)
        await env.close()


@PROFILE
@given(
    reqs=st.lists(
        st.tuples(st.integers(0, 1), st.integers(0, 2), st.booleans()), min_size=1, max_size=16
    )
)
def test_property_22_manage_links_rate_limit(reqs):
    """Feature: manage-booking-emails, Property 22: Manage-links rate limit"""
    asyncio.run(_p22(reqs))


def test_property_22_exact_thresholds():
    async def run():
        env = await LEnv().setup()
        set_email_sender(FakeEmailSender())
        try:
            for _ in range(3):
                assert (await env.request("x@example.com", ip="1.1.1.1")).status_code == 202
            r = await env.request("X@example.com", ip="1.1.1.1")
            assert r.status_code == 429 and "retry-after" in r.headers
            env.email_limiter.reset()
            for i in range(10):
                assert (await env.request(f"u{i}@example.com", ip="2.2.2.2")).status_code == 202
            r = await env.request("u99@example.com", ip="2.2.2.2")
            assert r.status_code == 429 and "retry-after" in r.headers
            await drain()
        finally:
            set_email_sender(None)
            await env.close()

    asyncio.run(run())


# ------------------------------------------------------------------ Examples

def test_invalid_email_is_422_and_unknown_slug_is_404():
    async def run():
        env = await LEnv().setup()
        set_email_sender(FakeEmailSender())
        try:
            for bad in ("", "nope", "a@b", "x y@example.com"):
                assert (await env.request(bad)).status_code == 422
            assert (await env.request("a@example.com", slug="missing")).status_code == 404
            # rejected requests are not counted
            assert env.ip_limiter._hits == {} and env.email_limiter._hits == {}
        finally:
            set_email_sender(None)
            await env.close()

    asyncio.run(run())


def test_202_returned_before_background_task_finishes():
    class GatedSender(FakeEmailSender):
        def __init__(self) -> None:
            super().__init__()
            self.gate = asyncio.Event()

        async def send(self, message):
            await self.gate.wait()
            await super().send(message)

    async def run():
        env = await LEnv().setup()
        sender = GatedSender()
        set_email_sender(sender)
        try:
            await env.book_for(0, "g@example.com")
            sender.gate.set()
            await drain()
            sender.gate.clear()
            sender.sent.clear()
            r = await env.request("g@example.com")
            assert r.status_code == 202
            assert sender.sent == []  # response arrived while the send is still blocked
            sender.gate.set()
            await drain()
            assert len(_links_mail(sender, "g@example.com")) == 1
        finally:
            set_email_sender(None)
            await env.close()

    asyncio.run(run())


def test_429_has_retry_after_header():
    async def run():
        env = await LEnv().setup()
        set_email_sender(FakeEmailSender())
        try:
            for _ in range(3):
                await env.request("r@example.com")
            r = await env.request("r@example.com")
            assert r.status_code == 429
            assert 1 <= int(r.headers["retry-after"]) <= 900
            await drain()
        finally:
            set_email_sender(None)
            await env.close()

    asyncio.run(run())
