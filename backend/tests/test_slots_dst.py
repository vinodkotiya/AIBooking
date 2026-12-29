"""Property 7: Slot timezone and DST correctness.

Feature: multi-tenant-booking-mvp, Property 7: Slot timezone and DST correctness

**Validates: Requirements 3.3, 3.4, 4.7, 14.4**
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.slots import WeeklyWindow, compute_slots

ZONES = [
    "America/New_York",
    "America/Los_Angeles",
    "America/Sao_Paulo",
    "Europe/London",
    "Europe/Berlin",
    "Africa/Cairo",
    "Asia/Kolkata",
    "Asia/Tokyo",
    "Australia/Sydney",
    "Australia/Lord_Howe",
    "Pacific/Auckland",
    "Pacific/Chatham",
    "UTC",
]

# Dates around well-known 2024/2025 DST transitions plus arbitrary dates.
TRANSITIONS = [
    date(2024, 3, 10),
    date(2024, 3, 31),
    date(2024, 4, 7),
    date(2024, 10, 6),
    date(2024, 10, 27),
    date(2024, 11, 3),
    date(2025, 3, 9),
    date(2025, 3, 30),
    date(2025, 10, 26),
    date(2025, 11, 2),
]

dates = st.one_of(
    st.builds(
        lambda d, off: d + timedelta(days=off),
        st.sampled_from(TRANSITIONS),
        st.integers(-2, 2),
    ),
    st.dates(min_value=date(2023, 1, 1), max_value=date(2026, 12, 31)),
)

minutes = st.integers(0, 24 * 60 - 1).map(lambda m: time(m // 60, m % 60))


@st.composite
def windows(draw):
    a = draw(st.integers(0, 24 * 60 - 30))
    b = draw(st.integers(a + 15, 24 * 60 - 1))
    return time(a // 60, a % 60), time(b // 60, b % 60)


@settings(max_examples=200, deadline=None)
@given(
    zone=st.sampled_from(ZONES),
    local_date=dates,
    window=windows(),
    duration=st.sampled_from([15, 30, 45, 60]),
    buffer=st.integers(0, 30),
)
def test_slots_respect_local_window_and_offset(zone, local_date, window, duration, buffer):
    # Feature: multi-tenant-booking-mvp, Property 7: Slot timezone and DST correctness
    tz = ZoneInfo(zone)
    w_start, w_end = window
    slots = compute_slots(
        tz=tz,
        local_date=local_date,
        duration_min=duration,
        buffer_min=buffer,
        weekly=[WeeklyWindow(local_date.weekday(), w_start, w_end)],
        entries=[],
        bookings=[],
        now_utc=datetime(2000, 1, 1, tzinfo=UTC),
    )
    for s in slots:
        assert s.tzinfo is not None and s.utcoffset() == timedelta(0)
        local = s.astimezone(tz)
        # Local wall clock start lies inside the configured window.
        assert local.date() == local_date
        assert w_start <= local.time() <= w_end
        # The slot end, converted back to local time, is also not past the window end.
        end_local = (s + timedelta(minutes=duration)).astimezone(tz)
        assert end_local.date() == local_date
        assert end_local.time() <= w_end
        # Displayed offset equals the zone's real offset at that instant.
        offset = local.utcoffset()
        assert offset == tz.utcoffset(local.replace(tzinfo=None), ) or local.fold == 1
        assert local.replace(tzinfo=None) - offset == s.replace(tzinfo=None)
        assert s.astimezone(tz).isoformat().endswith(
            "Z" if offset == timedelta(0) else f"{'+' if offset >= timedelta(0) else '-'}"
            f"{abs(offset) // timedelta(hours=1):02d}:"
            f"{abs(offset) % timedelta(hours=1) // timedelta(minutes=1):02d}"
        ) or offset == timedelta(0)
