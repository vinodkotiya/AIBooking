"""Property tests for the manage details response and uniform 404.

Feature: manage-booking-emails
Property 6: Private data stays private
Property 4 (endpoint part): every invalid token gets the identical 404 on every endpoint
**Validates: Requirements 2.6, 9.2, 9.3, 9.4, 3.6, 8.3, 20.1**
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
from bson import ObjectId
from fastapi import FastAPI
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from app.email.notify import drain
from app.email.sender import set_email_sender
from app.ratelimit import manage_rate_limit, rate_limit
from app.repo.manage_tokens import ManageTokens, hash_token, new_token
from app.routers import manage, public
from tests.conftest import make_repos
from tests.fakes.fake_email import FakeEmailSender
from tests.seed import seed_booking, seed_provider, seed_service_v2, seed_tenant

SLUG = "acme"
BASE = datetime(2035, 6, 12, 9, 0, tzinfo=timezone.utc)
PROFILE = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])

DETAIL_KEYS = {
    "booking_ref", "status", "start_datetime", "end_datetime", "timezone", "timezone_abbr",
    "duration_minutes", "service_name", "provider_name", "session_type", "location", "map_url",
    "meeting_link", "price", "hide_price", "currency", "payment_url", "customer_name",
    "customer_email_masked", "tenant", "cutoff_hours", "can_cancel", "can_reschedule", "reason",
    "reschedule_count", "calendar_links", "book_again_path",
}
TENANT_KEYS = {
    "name", "slug", "logo_url", "theme", "business_phone", "business_email", "provider_label",
}
NOT_FOUND = {"detail": "Booking not found"}


async def _env(*, hide_price=False, booking_type="free", business=None, notification=None):
    repos = make_repos()
    tid = await seed_tenant(repos, SLUG, name="Acme")
    item = await repos.tenants.read_item(str(tid), str(tid))
    item.update(business or {})
    if notification:
        item["notification_email"] = notification
    await repos.tenants.replace_item(str(tid), item)
    weekly = [{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)]
    pid = await seed_provider(repos, tid, name="Pat", weekly_hours=weekly, buffer_minutes=0)
    extra = {}
    if booking_type == "prepay":
        extra = {"booking_type": "prepay", "payment_url": "https://pay.example/x"}
    sid = await seed_service_v2(
        repos, tid, pid, name="Svc", session_type="in_person", meeting_link=None,
        location="Room 1",
        duration_prices=[
            {"duration_minutes": 30, "price": Decimal("45.00"), "hide_price": hide_price}
        ],
        **extra,
    )
    app = FastAPI()
    app.include_router(public.router)
    app.include_router(manage.router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[rate_limit] = lambda: None
    app.dependency_overrides[manage_rate_limit] = lambda: None
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    )
    return repos, tid, pid, sid, client


names = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=3, max_size=10)
locals_ = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=2, max_size=12)
domains = st.sampled_from(["gmail.com", "example.org", "mail.co.uk"])
digits = st.text(alphabet="0123456789", min_size=7, max_size=9)


# Feature: manage-booking-emails, Property 6: Private data stays private
@PROFILE
@given(
    name=names,
    local=locals_,
    domain=domains,
    phone_digits=digits,
    hide_price=st.booleans(),
    booking_type=st.sampled_from(["free", "prepay"]),
    notif_local=locals_,
    with_business=st.booleans(),
)
def test_property_6_private_data_stays_private(
    name, local, domain, phone_digits, hide_price, booking_type, notif_local, with_business
):
    async def run():
        set_email_sender(FakeEmailSender())
        notification = f"notify-{notif_local}@private-notify.example"
        business = (
            {"business_phone": "+1 604 555 0100", "business_email": "hello@acme.ca",
             "cancellation_cutoff_hours": 12}
            if with_business else {}
        )
        repos, tid, pid, sid, client = await _env(
            hide_price=hide_price, booking_type=booking_type, business=business,
            notification=notification,
        )
        try:
            email = f"{local}@{domain}"
            phone = f"+9{phone_digits}"
            resp = await client.post(
                f"/api/public/tenants/{SLUG}/bookings",
                json={
                    "provider_id": str(pid), "service_id": str(sid),
                    "start_datetime": BASE.isoformat(), "duration": 30,
                    "customer_name": name, "customer_email": email, "customer_phone": phone,
                },
            )
            await drain()
            assert resp.status_code == 201, resp.text
            created = resp.json()
            token = created["manage_token"]
            r = await client.get(f"/api/public/manage/{token}")
            assert r.status_code == 200, r.text
            body = r.json()
            assert set(body) == DETAIL_KEYS
            assert set(body["tenant"]) == TENANT_KEYS
            assert body["customer_email_masked"] == f"{local[0]}***@{domain}"
            assert body["hide_price"] is hide_price
            if hide_price:
                assert body["price"] is None
            else:
                assert body["price"] == "45.00"
            text = json.dumps(body)
            for secret in (
                phone, email, str(tid), hash_token(token), notification, created["id"],
                str(pid), str(sid),
            ):
                assert secret not in text, secret
            for key in ("customer_phone", "customer_email", "tenant_id", "manage_token_hash",
                        "notification_email", "id", "_id"):
                assert f'"{key}"' not in text
            assert r.headers["cache-control"] == "no-store"

            # public tenant response never exposes the new private fields
            t = await client.get(f"/api/public/tenants/{SLUG}")
            assert t.status_code == 200, t.text
            ttext = json.dumps(t.json())
            for key in ("business_phone", "business_email", "cancellation_cutoff_hours",
                        "notification_email"):
                assert key not in t.json()
            assert notification not in ttext
        finally:
            await client.aclose()
            set_email_sender(None)

    asyncio.run(run())


junk_tokens = st.text(
    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-!$'()*+,;=:@",
    min_size=1, max_size=80,
)


async def _all_endpoints(client, token):
    p = f"/api/public/manage/{token}"
    return [
        await client.get(p),
        await client.get(p + "/calendar.ics"),
        await client.post(p + "/cancel"),
        await client.get(p + "/available-dates"),
        await client.get(p + "/slots", params={"date": "2035-06-12"}),
        await client.post(p + "/reschedule", json={"start_datetime": BASE.isoformat()}),
    ]


# Feature: manage-booking-emails, Property 4: Uniform not found (endpoint part)
@PROFILE
@given(junk=junk_tokens, kind=st.sampled_from(["junk", "unknown", "expired"]))
def test_property_4_every_invalid_token_gets_identical_404(junk, kind):
    async def run():
        repos, tid, pid, sid, client = await _env()
        try:
            if kind == "junk":
                token = junk
            elif kind == "unknown":
                token = new_token()
            else:
                past = datetime.now(timezone.utc) - timedelta(days=1)
                bid = await seed_booking(
                    repos, tid, sid, pid, BASE, BASE + timedelta(minutes=30),
                    provider_id=pid, manage_expires_at=past,
                )
                token = await ManageTokens(repos).issue(tid, bid)
            for resp in await _all_endpoints(client, token):
                assert resp.status_code == 404, (resp.request.url, resp.text)
                assert resp.json() == NOT_FOUND
        finally:
            await client.aclose()

    asyncio.run(run())
