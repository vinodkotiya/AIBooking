"""slot_loader loads from the provider (Req 4.6, 9.1-9.6)."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone

from bson import ObjectId

from app.domain.slot_loader import slots_for
from tests.conftest import make_repos
from tests.seed import seed_availability, seed_booking, seed_provider

TID = ObjectId()
DAY = date(2030, 1, 7)  # Monday
NOW = datetime(2029, 1, 1, tzinfo=timezone.utc)
TENANT = {"_id": TID, "timezone": "UTC"}
HOURS = [{"weekday": 0, "start": "09:00:00", "end": "11:00:00"}]
BASE = datetime(2030, 1, 7, 9, tzinfo=timezone.utc)


async def _provider(repos, **fields):
    pid = await seed_provider(repos, TID, **fields)
    return await repos.scoped("services", TID, "provider").get(pid)


def _run(coro):
    return asyncio.run(coro)


def test_no_weekly_hours_gives_no_slots():
    async def go():
        repos = make_repos()
        p = await _provider(repos, weekly_hours=[])
        return await slots_for(repos, TENANT, p, DAY, 30, NOW)

    assert _run(go()) == []


def test_weekly_hours_from_provider():
    async def go():
        repos = make_repos()
        p = await _provider(repos, weekly_hours=HOURS, buffer_minutes=0)
        return await slots_for(repos, TENANT, p, DAY, 60, NOW)

    got = _run(go())
    assert got == [BASE + timedelta(minutes=m) for m in range(0, 61, 15)]


def test_booking_of_other_provider_is_ignored_and_buffer_applies():
    async def go():
        repos = make_repos()
        a = await _provider(repos, weekly_hours=HOURS, buffer_minutes=30)
        b = await _provider(repos, weekly_hours=HOURS, buffer_minutes=30)
        sid = ObjectId()
        await seed_booking(
            repos, TID, sid, a["_id"], BASE, BASE + timedelta(minutes=30),
            provider_id=a["_id"],
            buffer_end_datetime=BASE + timedelta(minutes=60),
        )
        return (
            await slots_for(repos, TENANT, a, DAY, 30, NOW),
            await slots_for(repos, TENANT, b, DAY, 30, NOW),
        )

    a_slots, b_slots = _run(go())
    assert BASE not in a_slots and BASE + timedelta(minutes=30) not in a_slots
    assert BASE + timedelta(minutes=60) in a_slots
    assert BASE in b_slots


def test_availability_filtered_by_provider():
    async def go():
        repos = make_repos()
        a = await _provider(repos, weekly_hours=HOURS)
        b = await _provider(repos, weekly_hours=HOURS)
        await seed_availability(
            repos, TID, provider_id=a["_id"], date=DAY.isoformat(),
            start_time="09:00:00", end_time="10:00:00", type="blocked",
        )
        return (
            await slots_for(repos, TENANT, a, DAY, 30, NOW),
            await slots_for(repos, TENANT, b, DAY, 30, NOW),
        )

    a_slots, b_slots = _run(go())
    assert BASE not in a_slots
    assert BASE in b_slots
