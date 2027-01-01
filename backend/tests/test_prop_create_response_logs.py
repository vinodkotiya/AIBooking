"""Create response additions and log hygiene.

Feature: manage-booking-emails
Property 23: Create response additions
Property 24: No secrets in logs
**Validates: Requirements 3.2, 3.8, 3.9, 15.1, 15.2, 15.3, 20.2**
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import timedelta

import httpx
from fastapi import FastAPI
from hypothesis import HealthCheck, given, settings, strategies as st

from app.config import get_settings
from app.db import CONTAINER_NAMES, get_repos
from app.domain.timeutil import utc_now
from app.email.notify import drain
from app.email.sender import set_email_sender
from app.ratelimit import (
    SlidingWindowRateLimiter,
    get_manage_links_email_limiter,
    get_manage_links_ip_limiter,
    manage_rate_limit,
    rate_limit,
)
from app.repo.manage_tokens import ManageTokens
from app.routers import manage, manage_links, public
from tests.fakes.fake_email import FakeEmailSender
from tests.test_prop_booking_routes_email_counter import BASE, SLUG, Env

PROFILE = settings(
    max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43,64}")


class MEnv(Env):
    async def setup(self, **kw) -> "MEnv":
        await super().setup(**kw)
        app = FastAPI()
        app.include_router(public.router)
        app.include_router(manage.router)
        app.include_router(manage_links.router)
        app.dependency_overrides[get_repos] = lambda: self.repos
        app.dependency_overrides[rate_limit] = lambda: None
        app.dependency_overrides[manage_rate_limit] = lambda: None
        ip_l = SlidingWindowRateLimiter(1000, 900.0)
        em_l = SlidingWindowRateLimiter(1000, 900.0)
        app.dependency_overrides[get_manage_links_ip_limiter] = lambda: ip_l
        app.dependency_overrides[get_manage_links_email_limiter] = lambda: em_l
        await self.client.aclose()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        )
        return self

    def dump_all(self) -> str:
        out = []
        for name in CONTAINER_NAMES:
            out.append(json.dumps(getattr(self.repos, name)._data, default=str, sort_keys=True))
        return "\n".join(out)


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- Property 23

async def _p23(offset: int, duration: int, booking_type: str, registry_fails: bool) -> None:
    env = await MEnv().setup(booking_type=booking_type)
    set_email_sender(FakeEmailSender())
    try:
        if registry_fails:
            env.repos.registry.fail_on("create_item", 1, RuntimeError("registry down"))
        resp = await env.book(offset, duration)
        await drain()
        assert resp.status_code == 201, resp.text
        body = resp.json()
        for k in ("id", "status", "start_datetime"):
            assert k in body
        if booking_type == "prepay":
            assert body["payment_url"] == "https://pay.example/x"
        assert "booking_ref" in body and body["customer_email"] == "c0@example.com"
        assert body["booking_ref"] == body["id"][-8:].upper()
        stored = await env.repos.bookings.read_item(body["id"], str(env.tenant_id))
        if registry_fails:
            assert body["manage_token"] is None
            assert body["manage_url"] is None
            assert body["calendar_links"] is None
            # The email step may later issue a fresh token for a booking without one
            # (legacy path), so only the response fields are asserted here.
        else:
            token = body["manage_token"]
            base = get_settings().public_base_url_clean
            assert token and body["manage_url"] == f"{base}/manage/{token}"
            assert set(body["calendar_links"]) == {"google", "outlook", "ics"}
            assert body["calendar_links"]["ics"].startswith(body["manage_url"])
            assert stored["manage_token_hash"] == _sha(token)
            assert token not in env.dump_all()
            resolved = await ManageTokens(env.repos).resolve(token, utc_now())
            assert resolved is not None
            assert str(resolved.booking["_id"]) == body["id"]
            assert resolved.tenant_id == str(env.tenant_id)
    finally:
        set_email_sender(None)
        await env.close()


@PROFILE
@given(
    offset=st.integers(0, 12).map(lambda i: i * 15),
    duration=st.sampled_from([15, 30, 45, 60]),
    booking_type=st.sampled_from(["free", "prepay"]),
    registry_fails=st.booleans(),
)
def test_property_23_create_response_additions(offset, duration, booking_type, registry_fails):
    """Feature: manage-booking-emails, Property 23: Create response additions"""
    asyncio.run(_p23(offset, duration, booking_type, registry_fails))


# ---------------------------------------------------------------- Property 24

class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []
        self._fmt = logging.Formatter()

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self._fmt.format(record))


async def _p24(local: str, offset: int, duration: int, fail_sends: bool, reg_fail: bool) -> None:
    email = f"{local}@example.com"
    env = await MEnv().setup()
    sender = FakeEmailSender(
        fail_for={email} if fail_sends else set(), error_text="send failed"
    )
    set_email_sender(sender)
    cap = _Capture()
    logger = logging.getLogger("app")
    old_level = logger.level
    logger.setLevel(logging.DEBUG)
    logger.addHandler(cap)
    try:
        if reg_fail:
            env.repos.registry.fail_on("create_item", 1, RuntimeError(f"down {email}"))
        payload = env.body(offset, duration)
        payload["customer_email"] = email
        resp = await env.client.post(f"/api/public/tenants/{SLUG}/bookings", json=payload)
        assert resp.status_code == 201, resp.text
        await drain()
        token = resp.json()["manage_token"]
        tokens = {token} if token else set()
        if token:
            base = f"/api/public/manage/{token}"
            assert (await env.client.get(base)).status_code == 200
            assert (await env.client.get(f"{base}/calendar.ics")).status_code == 200
            assert (await env.client.get(f"{base}/slots", params={"date": "2035-06-12"})).status_code == 200
            new_start = (BASE + timedelta(minutes=300)).isoformat()
            rs = await env.client.post(f"{base}/reschedule", json={"start_datetime": new_start})
            assert rs.status_code == 200, rs.text
            await drain()
        # unknown token
        assert (await env.client.get("/api/public/manage/" + "A" * 43)).status_code == 404
        # manage-links
        ml = await env.client.post(
            f"/api/public/tenants/{SLUG}/manage-links", json={"email": email.upper()}
        )
        assert ml.status_code == 202
        await drain()
        if token:
            cx = await env.client.post(f"/api/public/manage/{token}/cancel")
            assert cx.status_code == 200, cx.text
            await drain()

        for m in sender.attempts:
            tokens.update(TOKEN_RE.findall(m.text + m.html))
        secrets = set(tokens) | {_sha(t) for t in tokens} | {email, email.upper()}
        for m in sender.attempts:
            secrets.add(m.text)
            secrets.add(m.html)
        assert sender.attempts, "emails were expected"
        log = "\n".join(cap.lines)
        for s in secrets:
            if s:
                assert s not in log, f"secret leaked into logs: {s[:12]}"
    finally:
        logger.removeHandler(cap)
        logger.setLevel(old_level)
        set_email_sender(None)
        await env.close()


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    local=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=5, max_size=12),
    offset=st.integers(0, 12).map(lambda i: i * 15),
    duration=st.sampled_from([15, 30, 45, 60]),
    fail_sends=st.booleans(),
    reg_fail=st.booleans(),
)
def test_property_24_no_secrets_in_logs(local, offset, duration, fail_sends, reg_fail):
    """Feature: manage-booking-emails, Property 24: No secrets in logs"""
    asyncio.run(_p24(local, offset, duration, fail_sends, reg_fail))
