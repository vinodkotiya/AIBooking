"""Example tests for the manage endpoints (ICS headers, rate limit, no-store, token flows).

Feature: manage-booking-emails
**Validates: Requirements 3.9, 8.1, 8.2, 9.7, 13.2, 13.3, 13.4**
"""
from __future__ import annotations

import asyncio

import httpx
from azure.cosmos.exceptions import CosmosHttpResponseError
from bson import ObjectId
from fastapi import FastAPI

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.email.notify import drain
from app.email.sender import set_email_sender
from app.ratelimit import rate_limit, reset_manage_limiters
from app.repo.codec import from_item
from app.routers import admin_bookings, manage, public
from tests.fakes.fake_email import FakeEmailSender
from tests.test_prop_booking_routes_email_counter import Env


class ManageEnv(Env):
    """Env plus the manage router; the manage rate limiter is NOT overridden."""

    async def setup(self, **kw) -> "ManageEnv":
        await super().setup(**kw)
        app = FastAPI()
        app.include_router(public.router)
        app.include_router(admin_bookings.router)
        app.include_router(manage.router)
        app.dependency_overrides[get_repos] = lambda: self.repos
        app.dependency_overrides[rate_limit] = lambda: None
        app.dependency_overrides[get_current_admin] = lambda: AdminContext(
            self.tenant_id, ObjectId(), "admin"
        )
        await self.client.aclose()
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        )
        return self

    def registry_ids(self) -> list[str]:
        return [i for items in self.repos.registry._data.values() for i in items]

    def booking_doc(self, booking_id: str) -> dict:
        return self.repos.bookings._data[str(self.tenant_id)][booking_id]


def _run(coro_fn):
    reset_manage_limiters()
    try:
        asyncio.run(coro_fn())
    finally:
        reset_manage_limiters()
        set_email_sender(None)


def test_ics_headers():
    async def run():
        env = await ManageEnv().setup()
        set_email_sender(FakeEmailSender())
        try:
            created = (await env.book(0)).json()
            r = await env.client.get(f"/api/public/manage/{created['manage_token']}/calendar.ics")
            assert r.status_code == 200
            assert r.headers["content-type"] == "text/calendar; charset=utf-8"
            assert (
                r.headers["content-disposition"]
                == f'attachment; filename="booking-{created["booking_ref"]}.ics"'
            )
            assert r.text.startswith("BEGIN:VCALENDAR")
        finally:
            await env.close()

    _run(run)


def test_manage_rate_limit_61st_request_is_429():
    async def run():
        env = await ManageEnv().setup()
        try:
            url = "/api/public/manage/" + "a" * 43
            codes = [(await env.client.get(url)).status_code for _ in range(60)]
            assert set(codes) == {404}
            r = await env.client.get(url)
            assert r.status_code == 429
            assert "retry-after" in r.headers
            reset_manage_limiters()
            assert (await env.client.get(url)).status_code == 404
        finally:
            await env.close()

    _run(run)


def test_no_store_on_all_manage_routes():
    async def run():
        env = await ManageEnv().setup()
        set_email_sender(FakeEmailSender())
        try:
            tok = (await env.book(0)).json()["manage_token"]
            base = f"/api/public/manage/{tok}"
            date = "2035-06-13"
            slots = await env.client.get(f"{base}/slots", params={"date": date})
            assert slots.status_code == 200, slots.text
            start = slots.json()["slots"][0]
            responses = {
                "details": await env.client.get(base),
                "ics": await env.client.get(f"{base}/calendar.ics"),
                "dates": await env.client.get(f"{base}/available-dates"),
                "slots": slots,
                "reschedule": await env.client.post(f"{base}/reschedule", json={"start_datetime": start}),
                "cancel": await env.client.post(f"{base}/cancel"),
                "not_found": await env.client.get("/api/public/manage/" + "b" * 43),
            }
            for name, r in responses.items():
                assert r.headers.get("cache-control") == "no-store", (name, r.status_code)
            assert responses["reschedule"].status_code == 200, responses["reschedule"].text
            assert responses["cancel"].status_code == 200, responses["cancel"].text
        finally:
            await env.close()

    _run(run)


def test_legacy_booking_remind_issues_token_and_stores_hash():
    async def run():
        env = await ManageEnv().setup()
        sender = FakeEmailSender()
        set_email_sender(sender)
        try:
            created = (await env.book(0)).json()
            await drain()
            bid = created["id"]
            doc = env.booking_doc(bid)
            doc.pop("manage_token_hash", None)
            doc.pop("manage_expires_at", None)
            registry_before = set(env.registry_ids())
            sender.sent.clear()
            r = await env.client.post(f"/api/admin/bookings/{bid}/remind")
            assert r.status_code == 200, r.text
            await drain()
            stored = from_item(env.booking_doc(bid))
            assert stored.get("manage_token_hash")
            assert stored.get("manage_expires_at") is not None
            new_ids = set(env.registry_ids()) - registry_before
            assert len(new_ids) == 1
            assert new_ids.pop() == "manage:" + stored["manage_token_hash"]
        finally:
            await env.close()

    _run(run)


def test_created_email_token_equals_response_token():
    async def run():
        env = await ManageEnv().setup()
        sender = FakeEmailSender()
        set_email_sender(sender)
        try:
            created = (await env.book(0)).json()
            await drain()
            token = created["manage_token"]
            customer = [m for m in sender.sent if m.to == "c0@example.com"]
            assert len(customer) == 1
            assert f"/manage/{token}" in customer[0].text
            assert f"/manage/{token}" in customer[0].html
        finally:
            await env.close()

    _run(run)


def test_token_issue_failure_still_sends_email_without_manage_links():
    async def run():
        env = await ManageEnv().setup()
        sender = FakeEmailSender()
        set_email_sender(sender)
        err = CosmosHttpResponseError(status_code=500, message="boom")
        # First create_item: the create route; second: the email's own issue attempt.
        env.repos.registry.fail_on("create_item", 1, err)
        env.repos.registry.fail_on("create_item", 2, err)
        try:
            resp = await env.book(0)
            assert resp.status_code == 201, resp.text
            assert resp.json()["manage_token"] is None
            await drain()
            customer = [m for m in sender.sent if m.to == "c0@example.com"]
            assert len(customer) == 1
            assert "/manage/" not in customer[0].text
            assert "/manage/" not in customer[0].html
        finally:
            await env.close()

    _run(run)


def test_registry_rolled_back_when_booking_creation_fails():
    async def run():
        env = await ManageEnv().setup()
        set_email_sender(FakeEmailSender())
        env.repos.bookings.fail_on(
            "create_item", 1, CosmosHttpResponseError(status_code=500, message="boom")
        )
        try:
            resp = await env.book(0)
            assert resp.status_code >= 500
            assert [i for i in env.registry_ids() if i.startswith("manage:")] == []
        finally:
            await env.close()

    _run(run)
