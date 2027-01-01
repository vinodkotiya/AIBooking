"""Manage reschedule: result, rollback, concurrency, and example tests.

Feature: manage-booking-emails
Property 17: Reschedule result
Property 18: Reschedule rollback
Property 19: Concurrent reschedule exclusivity
**Validates: Requirements 11.1, 11.2, 11.3, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 12.9**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
from azure.cosmos.exceptions import CosmosAccessConditionFailedError
from fastapi import FastAPI
from hypothesis import given, strategies as st

from app.db import get_repos
from app.email.notify import drain
from app.email.sender import set_email_sender
from app.ratelimit import manage_rate_limit
from app.repo.booking_service import RescheduleConflict
from app.repo.claims import claim_cells, claim_id
from app.repo.codec import from_item, to_item
from app.repo.manage_tokens import expiry_for
from app.routers import manage
from tests.fakes.fake_email import FakeEmailSender
from tests.test_prop_booking_routes_email_counter import BASE, PROFILE, SLUG, Env

SLOW = PROFILE  # 100 examples, no deadline


class MEnv(Env):
    async def setup(self, **kw) -> "MEnv":
        await super().setup(**kw)
        app = FastAPI()
        app.include_router(manage.router)
        app.dependency_overrides[get_repos] = lambda: self.repos
        app.dependency_overrides[manage_rate_limit] = lambda: None
        self.mclient = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        )
        return self

    async def close(self) -> None:
        await self.mclient.aclose()
        await super().close()

    async def book_token(self, offset: int, duration: int = 30, i: int = 0) -> tuple[str, str]:
        r = await self.book(offset, duration, i)
        assert r.status_code == 201, r.text
        return r.json()["manage_token"], r.json()["id"]

    def claims(self) -> set[str]:
        return set(self.repos.slot_claims._data.get(str(self.tenant_id), {}))

    async def raw_booking(self, bid: str) -> dict:
        return await self.repos.bookings.read_item(bid, str(self.tenant_id))

    async def booking(self, bid: str) -> dict:
        return from_item(await self.raw_booking(bid))

    def cells_of(self, b: dict) -> set[str]:
        buf = b.get("buffer_end_datetime") or b["end_datetime"]
        return {claim_id(self.provider_id, c) for c in claim_cells(b["start_datetime"], buf)}

    async def slots(self, token: str, date: str = "2035-06-12") -> list[str]:
        r = await self.mclient.get(f"/api/public/manage/{token}/slots", params={"date": date})
        assert r.status_code == 200, r.text
        return r.json()["slots"]

    async def later_slots(self, token: str, min_offset: int = 120) -> list[str]:
        lo = BASE + timedelta(minutes=min_offset)
        return [s for s in await self.slots(token) if datetime.fromisoformat(s) >= lo]

    async def resched(self, token: str, start: str):
        return await self.mclient.post(
            f"/api/public/manage/{token}/reschedule", json={"start_datetime": start}
        )

    async def edit_booking(self, bid: str, **changes) -> None:
        raw = await self.raw_booking(bid)
        doc = from_item(raw)
        doc.update(changes)
        await self.repos.bookings.replace_item(bid, to_item(doc))


def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- Property 17

async def _p17(duration, buffer, old_offset, pick) -> None:
    env = await MEnv().setup(buffer=buffer, booking_count=5)
    set_email_sender(FakeEmailSender())
    try:
        token, bid = await env.book_token(old_offset, duration)
        before = await env.booking(bid)
        count_before = await env.counter()
        offered = await env.later_slots(token, old_offset + 120)
        assert offered
        target = offered[pick % len(offered)]
        resp = await env.resched(token, target)
        await drain()
        assert resp.status_code == 200, resp.text
        after = await env.booking(bid)
        new_start = datetime.fromisoformat(target).astimezone(timezone.utc)
        new_end = new_start + timedelta(minutes=duration)
        assert after["start_datetime"] == new_start
        assert after["end_datetime"] == new_end
        assert after["status"] == before["status"]
        assert after["reschedule_count"] == before["reschedule_count"] + 1 == 1
        assert after["rescheduled_at"] is not None
        assert after["manage_expires_at"] == expiry_for(new_end)
        assert await env.counter() == count_before == 6
        assert env.claims() == env.cells_of(after)
        # a start that is not offered (the booking's own new slot) is rejected, no change
        snap = env.claims()
        bad = await env.resched(token, target)
        assert bad.status_code == 409 and bad.json()["detail"] == "That time was just taken"
        assert env.claims() == snap
        assert (await env.booking(bid))["start_datetime"] == new_start
    finally:
        set_email_sender(None)
        await env.close()


@SLOW
@given(
    duration=st.sampled_from([15, 30, 45, 60]),
    buffer=st.sampled_from([0, 15, 30]),
    old_offset=st.sampled_from([0, 15, 30, 60]),
    pick=st.integers(0, 200),
)
def test_property_17_reschedule_result(duration, buffer, old_offset, pick):
    """Feature: manage-booking-emails, Property 17: Reschedule result"""
    _run(_p17(duration, buffer, old_offset, pick))


# ---------------------------------------------------------------- Property 18

def _etag_fail() -> Exception:
    return CosmosAccessConditionFailedError(status_code=412, message="Precondition failed.")


async def _p18(kind, duration, target_off, nth) -> None:
    env = await MEnv().setup()
    set_email_sender(FakeEmailSender())
    try:
        token, bid = await env.book_token(0, duration)
        before = await env.booking(bid)
        claims_before = env.claims()
        new_start = BASE + timedelta(minutes=target_off)
        new_end = new_start + timedelta(minutes=duration)
        n_cells = len(claim_cells(new_start, new_end))
        if kind == "conflict":
            # another booking holds the last cell(s) of the target time
            blocker_off = target_off + duration - 15
            await env.book_token(blocker_off, 15, i=1)
            claims_before = env.claims()
            try:
                await env.repos.booking_service.reschedule_booking(
                    env.tenant_id, before["_id"], env.provider_id,
                    new_start, new_end, new_end, datetime.now(timezone.utc),
                )
                raise AssertionError("expected RescheduleConflict")
            except RescheduleConflict:
                pass
        else:
            if kind == "etag":
                env.repos.bookings.fail_on("replace_item", 1, _etag_fail())
            elif kind == "replace_error":
                env.repos.bookings.fail_on("replace_item", 1, RuntimeError("boom"))
            else:  # claim failure on the nth created cell
                env.repos.slot_claims.fail_on("create_item", 1 + (nth % n_cells), RuntimeError("boom"))
            resp = await env.resched(token, new_start.isoformat())
            assert resp.status_code in (409, 500, 503), resp.text
            if kind == "etag":
                assert resp.status_code == 409
        after = await env.booking(bid)
        assert after["start_datetime"] == before["start_datetime"]
        assert after["end_datetime"] == before["end_datetime"]
        assert after.get("reschedule_count", 0) == before.get("reschedule_count", 0)
        assert env.claims() == claims_before
    finally:
        set_email_sender(None)
        await env.close()


@SLOW
@given(
    kind=st.sampled_from(["conflict", "etag", "replace_error", "claim"]),
    duration=st.sampled_from([30, 45, 60]),
    target_off=st.sampled_from([120, 150, 180, 240]),
    nth=st.integers(0, 10),
)
def test_property_18_reschedule_rollback(kind, duration, target_off, nth):
    """Feature: manage-booking-emails, Property 18: Reschedule rollback"""
    _run(_p18(kind, duration, target_off, nth))


# ---------------------------------------------------------------- Property 19

async def _p19_many(k: int) -> None:
    env = await MEnv().setup()
    set_email_sender(FakeEmailSender())
    try:
        toks = []
        for i in range(k):
            toks.append(await env.book_token(i * 15, 15, i))
        target = (BASE + timedelta(minutes=240)).isoformat()
        rs = await asyncio.gather(*(env.resched(t, target) for t, _ in toks))
        codes = sorted(r.status_code for r in rs)
        assert codes == [200] + [409] * (k - 1), codes
        expected: set[str] = set()
        moved = 0
        for _, bid in toks:
            b = await env.booking(bid)
            if b["start_datetime"] == datetime.fromisoformat(target).astimezone(timezone.utc):
                moved += 1
            expected |= env.cells_of(b)
        assert moved == 1
        assert env.claims() == expected
    finally:
        set_email_sender(None)
        await env.close()


@SLOW
@given(k=st.integers(2, 6))
def test_property_19_concurrent_reschedules_one_winner(k):
    """Feature: manage-booking-emails, Property 19: Concurrent reschedule exclusivity"""
    _run(_p19_many(k))


async def _p19_cancel_race(duration, cancel_first) -> None:
    env = await MEnv().setup()
    set_email_sender(FakeEmailSender())
    try:
        token, bid = await env.book_token(0, duration)
        target = (BASE + timedelta(minutes=180)).isoformat()
        cancel = env.mclient.post(f"/api/public/manage/{token}/cancel")
        move = env.resched(token, target)
        coros = [cancel, move] if cancel_first else [move, cancel]
        results = await asyncio.gather(*coros)
        cr, mr = (results[0], results[1]) if cancel_first else (results[1], results[0])
        assert cr.status_code in (200, 409) and mr.status_code in (200, 409)
        b = await env.booking(bid)
        if b["status"] == "cancelled":
            assert env.claims() == set()
        else:
            assert mr.status_code == 200 and cr.status_code == 409
            assert env.claims() == env.cells_of(b)
    finally:
        set_email_sender(None)
        await env.close()


@SLOW
@given(duration=st.sampled_from([15, 30, 60]), cancel_first=st.booleans())
def test_property_19_cancel_versus_reschedule(duration, cancel_first):
    """Feature: manage-booking-emails, Property 19: Concurrent reschedule exclusivity (cancel race)"""
    _run(_p19_cancel_race(duration, cancel_first))


# ------------------------------------------------------------ example tests

def test_cancelled_booking_gives_409_and_no_claims():
    async def run():
        env = await MEnv().setup()
        set_email_sender(FakeEmailSender())
        try:
            token, bid = await env.book_token(0)
            c = await env.mclient.post(f"/api/public/manage/{token}/cancel")
            assert c.status_code == 200
            r = await env.resched(token, (BASE + timedelta(minutes=180)).isoformat())
            assert r.status_code == 409
            assert r.json()["detail"] == "Booking is already cancelled"
            assert env.claims() == set()
            assert (await env.booking(bid))["status"] == "cancelled"
        finally:
            set_email_sender(None)
            await env.close()

    _run(run())


def test_reschedule_sends_emails_to_three_audiences():
    async def run():
        env = await MEnv().setup()
        sender = FakeEmailSender()
        set_email_sender(sender)
        try:
            token, _ = await env.book_token(0)
            await drain()
            sender.sent.clear()
            sender.attempts.clear()
            slots = await env.later_slots(token)
            r = await env.resched(token, slots[0])
            await drain()
            assert r.status_code == 200
            assert {m.to for m in sender.sent} == {
                "c0@example.com", "prov@example.com", "admin@example.com",
            }
            assert all("reschedul" in m.subject.lower() for m in sender.sent)
        finally:
            set_email_sender(None)
            await env.close()

    _run(run())


def test_slots_and_dates_match_public_shape():
    async def run():
        env = await MEnv().setup()
        set_email_sender(FakeEmailSender())
        try:
            token, _ = await env.book_token(0, 30)
            m = await env.mclient.get(
                f"/api/public/manage/{token}/slots", params={"date": "2035-06-12"}
            )
            p = await env.client.get(
                f"/api/public/tenants/{SLUG}/services/{env.service_id}/slots",
                params={"date": "2035-06-12", "duration": 30},
            )
            assert m.status_code == p.status_code == 200
            assert m.json() == p.json()
            assert set(m.json()) == {"timezone", "date", "duration", "slots"}
            md = await env.mclient.get(
                f"/api/public/manage/{token}/available-dates",
                params={"from": "2035-06-10", "days": 7},
            )
            pd = await env.client.get(
                f"/api/public/tenants/{SLUG}/services/{env.service_id}/available-dates",
                params={"duration": 30, "from": "2035-06-10", "days": 7},
            )
            assert md.status_code == pd.status_code == 200
            assert md.json() == pd.json()
            assert set(md.json()) == {"timezone", "dates"}
            assert md.headers["cache-control"] == "no-store"
        finally:
            set_email_sender(None)
            await env.close()

    _run(run())


def test_409_reasons_for_slots_and_reschedule():
    async def run():
        env = await MEnv().setup()
        set_email_sender(FakeEmailSender())
        try:
            now = datetime.now(timezone.utc)
            target = (BASE + timedelta(minutes=180)).isoformat()

            async def reasons(token):
                out = []
                for call in (
                    env.mclient.get(f"/api/public/manage/{token}/slots", params={"date": "2035-06-12"}),
                    env.mclient.get(f"/api/public/manage/{token}/available-dates"),
                    env.resched(token, target),
                ):
                    r = await call
                    assert r.status_code == 409, r.text
                    out.append(r.json()["detail"])
                return out

            # cutoff
            t1, b1 = await env.book_token(0, 30, 1)
            await env.edit_booking(b1, start_datetime=now + timedelta(hours=1),
                                   end_datetime=now + timedelta(hours=2))
            assert set(await reasons(t1)) == {"Changes are not allowed within 24 hours of the start"}
            # past
            await env.edit_booking(b1, start_datetime=now - timedelta(hours=2),
                                   end_datetime=now - timedelta(hours=1))
            assert set(await reasons(t1)) == {"Booking has already started"}
            # unavailable (service inactive)
            t2, _ = await env.book_token(60, 30, 2)
            raw = await env.repos.services.read_item(str(env.service_id), str(env.tenant_id))
            raw["active"] = False
            await env.repos.services.replace_item(str(env.service_id), raw)
            assert set(await reasons(t2)) == {"This booking can't be rescheduled online"}
        finally:
            set_email_sender(None)
            await env.close()

    _run(run())


def test_days_bounds():
    async def run():
        env = await MEnv().setup()
        set_email_sender(FakeEmailSender())
        try:
            token, _ = await env.book_token(0)
            url = f"/api/public/manage/{token}/available-dates"
            for days, code in ((0, 422), (1, 200), (60, 200), (61, 422)):
                r = await env.mclient.get(url, params={"from": "2035-06-10", "days": days})
                assert r.status_code == code, (days, r.text)
        finally:
            set_email_sender(None)
            await env.close()

    _run(run())
