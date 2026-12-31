"""Property 1: available_dates equals the dates for which slots_for is non-empty."""
import asyncio
from datetime import date, datetime, time, timedelta, timezone

from hypothesis import given, settings, strategies as st

from app.domain.slot_loader import available_dates, slots_for
from tests.conftest import make_repos
from tests.seed import seed_availability, seed_booking, seed_provider, seed_tenant

TZS = [
    "UTC",
    "America/Toronto",
    "America/New_York",
    "Europe/London",
    "Australia/Lord_Howe",
    "Asia/Kolkata",
    "Pacific/Auckland",
]

START_MIN = date(2025, 1, 1)


def _t(minutes: int) -> time:
    return time(minutes // 60, minutes % 60)


@st.composite
def _interval(draw):
    s = draw(st.integers(0, 22 * 4 - 1)) * 15
    e = draw(st.integers(s // 15 + 1, 24 * 4 - 1)) * 15
    return _t(s), _t(e)


weekly_st = st.lists(
    st.tuples(st.integers(0, 6), _interval()), min_size=0, max_size=8
)
entry_st = st.tuples(
    st.integers(0, 20), st.sampled_from(["blocked", "available"]), _interval()
)
booking_st = st.tuples(
    st.integers(0, 20 * 24 * 4), st.integers(1, 8) , st.sampled_from(["confirmed", "pending", "cancelled"])
)


@settings(max_examples=100, deadline=None)
@given(
    weekly=weekly_st,
    entries=st.lists(entry_st, max_size=6),
    bookings=st.lists(booking_st, max_size=6),
    buffer=st.sampled_from([0, 5, 10, 15, 30]),
    duration=st.sampled_from([15, 30, 45, 60]),
    tz=st.sampled_from(TZS),
    start=st.dates(date(2025, 1, 1), date(2025, 12, 31)),
    days=st.integers(1, 21),
    now_offset_h=st.integers(-48, 24 * 10),
)
def test_available_dates_equal_dates_with_slots(
    weekly, entries, bookings, buffer, duration, tz, start, days, now_offset_h
):
    """Feature: booking-date-availability, Property 1: Available dates equal the dates with slots"""
    repos = make_repos()
    base_utc = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    now = base_utc + timedelta(hours=now_offset_h)

    async def run():
        tid = await seed_tenant(repos, "acme", tz=tz)
        pid = await seed_provider(
            repos,
            tid,
            name="p",
            buffer_minutes=buffer,
            weekly_hours=[
                {"weekday": wd, "start": s.isoformat(), "end": e.isoformat()}
                for wd, (s, e) in weekly
            ],
        )
        for off, typ, (s, e) in entries:
            d = start + timedelta(days=off)
            await seed_availability(
                repos,
                tid,
                provider_id=pid,
                date=d.isoformat(),
                start_time=s.isoformat(),
                end_time=e.isoformat(),
                type=typ,
            )
        for q_off, n, status in bookings:
            b_start = base_utc + timedelta(minutes=15 * q_off)
            b_end = b_start + timedelta(minutes=15 * n)
            await seed_booking(
                repos,
                tid,
                ObjectIdLike(),
                pid,
                b_start,
                b_end,
                provider_id=pid,
                status=status,
                buffer_end_datetime=b_end + timedelta(minutes=buffer),
            )
        tenant = {"_id": tid, "timezone": tz}
        provider = {
            "_id": pid,
            "buffer_minutes": buffer,
            "weekly_hours": [
                {"weekday": wd, "start": s.isoformat(), "end": e.isoformat()}
                for wd, (s, e) in weekly
            ],
        }
        got = await available_dates(repos, tenant, provider, start, days, duration, now)
        expected = []
        for i in range(days):
            d = start + timedelta(days=i)
            if await slots_for(repos, tenant, provider, d, duration, now):
                expected.append(d)
        assert got == expected
        assert got == sorted(set(got))

    asyncio.run(run())


def ObjectIdLike():
    from bson import ObjectId

    return ObjectId()
