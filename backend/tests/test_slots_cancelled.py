"""Feature: multi-tenant-booking-mvp, Property 6: Cancelled bookings do not occupy time

**Validates: Requirements 4.6, 13.4**
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from hypothesis import given, settings, strategies as st

from app.domain.slots import (
    AvailabilityEntry,
    BookingSpan,
    WeeklyWindow,
    compute_slots,
)

UTC = timezone.utc
TZ = ZoneInfo("America/New_York")
BASE_DATE = date(2025, 6, 2)  # Monday

times = st.integers(0, 23 * 4 + 3).map(lambda n: time(n // 4, (n % 4) * 15))


@st.composite
def windows(draw):
    s = draw(st.integers(0, 90))
    e = draw(st.integers(s + 1, 95))
    return time(s // 4, (s % 4) * 15), time(e // 4, (e % 4) * 15)


@st.composite
def weekly_hours(draw):
    out = []
    for _ in range(draw(st.integers(1, 3))):
        s, e = draw(windows())
        out.append(WeeklyWindow(weekday=BASE_DATE.weekday(), start=s, end=e))
    return out


@st.composite
def entries(draw):
    out = []
    for _ in range(draw(st.integers(0, 3))):
        s, e = draw(windows())
        out.append(
            AvailabilityEntry(
                date=BASE_DATE,
                start=s,
                end=e,
                type=draw(st.sampled_from(["blocked", "available"])),
            )
        )
    return out


@st.composite
def bookings(draw):
    out = []
    for _ in range(draw(st.integers(0, 5))):
        offset = draw(st.integers(-12 * 60, 36 * 60))
        dur = draw(st.sampled_from([15, 30, 45, 60]))
        buf = draw(st.integers(0, 30))
        start = datetime(2025, 6, 1, 12, 0, tzinfo=UTC) + timedelta(minutes=offset)
        end = start + timedelta(minutes=dur)
        out.append(
            BookingSpan(
                start_utc=start,
                end_utc=end,
                buffer_end_utc=end + timedelta(minutes=buf),
                status=draw(st.sampled_from(["confirmed", "pending", "cancelled"])),
            )
        )
    return out


NOW = datetime(2025, 6, 1, 0, 0, tzinfo=UTC)


def _slots(weekly, ents, bks, duration, buffer):
    return compute_slots(
        tz=TZ,
        local_date=BASE_DATE,
        duration_min=duration,
        buffer_min=buffer,
        weekly=weekly,
        entries=ents,
        bookings=bks,
        now_utc=NOW,
    )


@settings(max_examples=200, deadline=None)
@given(
    weekly=weekly_hours(),
    ents=entries(),
    bks=bookings(),
    idx=st.integers(0, 100),
    duration=st.sampled_from([15, 30, 45, 60]),
    buffer=st.integers(0, 30),
)
def test_cancelled_bookings_do_not_occupy_time(weekly, ents, bks, idx, duration, buffer):
    # Feature: multi-tenant-booking-mvp, Property 6: Cancelled bookings do not occupy time
    if not bks:
        return
    i = idx % len(bks)
    before = _slots(weekly, ents, bks, duration, buffer)

    cancelled = list(bks)
    cancelled[i] = replace(bks[i], status="cancelled")
    after = _slots(weekly, ents, cancelled, duration, buffer)

    removed = bks[:i] + bks[i + 1 :]
    without = _slots(weekly, ents, removed, duration, buffer)

    assert set(before) <= set(after)
    assert after == without


def test_cancelling_frees_the_slot_example():
    weekly = [WeeklyWindow(BASE_DATE.weekday(), time(9, 0), time(10, 0))]
    start = datetime(2025, 6, 2, 13, 0, tzinfo=UTC)  # 09:00 EDT
    live = BookingSpan(start, start + timedelta(minutes=60), start + timedelta(minutes=60), "confirmed")
    assert _slots(weekly, [], [live], 60, 0) == []
    freed = _slots(weekly, [], [replace(live, status="cancelled")], 60, 0)
    assert freed == [start]
