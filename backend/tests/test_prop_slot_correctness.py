"""Feature: provider-services-pricing, Property 10: Slot correctness.

**Validates: Requirements 4.6, 9.1, 9.2, 9.3, 9.5, 9.6**
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.domain.slot_loader import slots_for
from app.domain.timeutil import local_to_utc
from tests.conftest import make_repos
from tests.seed import seed_availability, seed_booking, seed_provider

TID = ObjectId()
NOW = datetime(2000, 1, 1, tzinfo=timezone.utc)

# (zone, DST transition dates in 2030)
ZONES = {
    "America/New_York": [date(2030, 3, 10), date(2030, 11, 3)],
    "Europe/London": [date(2030, 3, 31), date(2030, 10, 27)],
    "Australia/Lord_Howe": [date(2030, 4, 7), date(2030, 10, 6)],
    "UTC": [date(2030, 6, 5)],
}
DURATIONS = [15, 30, 45, 60, 90, 120]


def _t(minutes: int) -> time:
    minutes = min(minutes, 1439)
    return time(minutes // 60, minutes % 60)


@st.composite
def scenario(draw):
    zone = draw(st.sampled_from(sorted(ZONES)))
    day = draw(st.sampled_from(ZONES[zone])) + timedelta(days=draw(st.integers(-2, 2)))
    # one or two non-overlapping weekly windows on the date's weekday (15-min grid)
    points = sorted(draw(st.lists(st.integers(0, 95), min_size=4, max_size=4, unique=True)))
    windows = [(points[0] * 15, points[1] * 15)]
    if draw(st.booleans()):
        windows.append((points[2] * 15, points[3] * 15))
    blocked = draw(
        st.lists(
            st.tuples(st.integers(0, 95), st.integers(1, 16)).map(
                lambda p: (p[0] * 15, min(p[0] + p[1], 95) * 15)
            ),
            max_size=3,
        )
    )
    day_start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) - timedelta(hours=14)
    bookings = draw(
        st.lists(
            st.tuples(
                st.integers(0, 38 * 4),  # 15-min offset from day_start (covers the local day)
                st.integers(1, 8),  # length in 15-min units
                st.sampled_from(["confirmed", "pending", "cancelled"]),
            ),
            max_size=4,
        )
    )
    return {
        "zone": zone,
        "day": day,
        "windows": windows,
        "blocked": blocked,
        "bookings": [(day_start + timedelta(minutes=15 * o), 15 * n, s) for o, n, s in bookings],
        "buffer": draw(st.sampled_from([0, 5, 10, 15, 30, 45])),
        "duration": draw(st.sampled_from(DURATIONS)),
    }


async def _run(sc):
    repos = make_repos()
    tz = ZoneInfo(sc["zone"])
    day = sc["day"]
    tenant = {"_id": TID, "timezone": sc["zone"]}
    weekly = [
        {"weekday": day.weekday(), "start": _t(s).isoformat(), "end": _t(e).isoformat()}
        for s, e in sc["windows"]
    ]
    pid = await seed_provider(
        repos, TID, weekly_hours=weekly, buffer_minutes=sc["buffer"], schema_version=2
    )
    other = await seed_provider(repos, TID, weekly_hours=weekly, schema_version=2)
    provider = await repos.scoped("services", TID, "provider").get(pid)
    for s, e in sc["blocked"]:
        await seed_availability(
            repos, TID, provider_id=pid, date=day.isoformat(),
            start_time=_t(s).isoformat(), end_time=_t(e).isoformat(),
            type="blocked", schema_version=2,
        )
    sid = ObjectId()
    for start, length, status in sc["bookings"]:
        end = start + timedelta(minutes=length)
        await seed_booking(
            repos, TID, sid, pid, start, end, provider_id=pid, status=status,
            buffer_end_datetime=end + timedelta(minutes=sc["buffer"]), schema_version=2,
        )
        # noise: same interval on another provider must not matter
        await seed_booking(
            repos, TID, sid, other, start, end, provider_id=other, status=status,
            buffer_end_datetime=end + timedelta(minutes=sc["buffer"]), schema_version=2,
        )
    slots = await slots_for(repos, tenant, provider, day, sc["duration"], NOW)

    dur = timedelta(minutes=sc["duration"])
    occupied = dur + timedelta(minutes=sc["buffer"])
    blocked_utc = []
    for s, e in sc["blocked"]:
        bs, be = local_to_utc(day, _t(s), tz), local_to_utc(day, _t(e), tz)
        if bs is not None and be is not None:
            blocked_utc.append((bs, be))
    live = [
        (st_, st_ + timedelta(minutes=n) + timedelta(minutes=sc["buffer"]))
        for st_, n, status in sc["bookings"]
        if status != "cancelled"
    ]

    assert slots == sorted(set(slots))
    for slot in slots:
        assert slot.tzinfo is not None and slot >= NOW
        ls, le = slot.astimezone(tz), (slot + dur).astimezone(tz)
        assert ls.date() == day and le.date() == day
        assert any(_t(s) <= ls.time() and le.time() <= _t(e) for s, e in sc["windows"]), slot
        assert not any(bs < slot + occupied and be > slot for bs, be in blocked_utc), slot
        assert not any(bs < slot + occupied and be > slot for bs, be in live), slot


@settings(max_examples=100, deadline=None)
@given(scenario())
def test_property_10_slot_correctness(sc):
    """Feature: provider-services-pricing, Property 10: Slot correctness"""
    asyncio.run(_run(sc))
