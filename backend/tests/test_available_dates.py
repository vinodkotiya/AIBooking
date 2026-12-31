"""available_dates returns the dates with slots (Req 1.1, 1.2)."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone

from bson import ObjectId

from app.domain.slot_loader import available_dates, slots_for
from tests.conftest import make_repos
from tests.seed import seed_provider

TID = ObjectId()
NOW = datetime(2029, 1, 1, tzinfo=timezone.utc)
TENANT = {"_id": TID, "timezone": "UTC"}
START = date(2030, 1, 7)  # Monday
HOURS = [
    {"weekday": 0, "start": "09:00:00", "end": "11:00:00"},
    {"weekday": 2, "start": "09:00:00", "end": "11:00:00"},
]


def test_available_dates_match_days_with_slots_ascending():
    async def go():
        repos = make_repos()
        pid = await seed_provider(repos, TID, weekly_hours=HOURS)
        p = await repos.scoped("services", TID, "provider").get(pid)
        got = await available_dates(repos, TENANT, p, START, 10, 30, NOW)
        expected = [
            START + timedelta(days=i)
            for i in range(10)
            if await slots_for(repos, TENANT, p, START + timedelta(days=i), 30, NOW)
        ]
        return got, expected

    got, expected = asyncio.run(go())
    assert got == expected
    assert got == [date(2030, 1, 7), date(2030, 1, 9), date(2030, 1, 14), date(2030, 1, 16)]


def test_no_weekly_hours_gives_no_dates():
    async def go():
        repos = make_repos()
        pid = await seed_provider(repos, TID, weekly_hours=[])
        p = await repos.scoped("services", TID, "provider").get(pid)
        return await available_dates(repos, TENANT, p, START, 7, 30, NOW)

    assert asyncio.run(go()) == []
