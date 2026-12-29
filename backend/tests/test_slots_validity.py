"""Feature: multi-tenant-booking-mvp, Property 4: Generated slots are valid

**Validates: Requirements 3.2, 3.6, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6**
"""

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

TZS = [
    "UTC",
    "America/New_York",
    "Europe/London",
    "Asia/Kolkata",
    "Australia/Sydney",
    "Pacific/Auckland",
]

# Wall-clock times on 15-minute marks, 00:00 to 23:45.
times = st.integers(0, 95).map(lambda i: time(i // 4, (i % 4) * 15))
dates = st.dates(date(2024, 1, 1), date(2025, 12, 31))


@st.composite
def ordered_pair(draw):
    a = draw(st.integers(0, 95))
    b = draw(st.integers(a + 1, 96))
    to_t = lambda i: time(i // 4, (i % 4) * 15) if i < 96 else time(23, 59)
    return to_t(a), to_t(b)


@st.composite
def scenarios(draw):
    tz = ZoneInfo(draw(st.sampled_from(TZS)))
    d = draw(dates)
    duration = draw(st.sampled_from([15, 30, 45, 60]))
    buffer = draw(st.sampled_from([0, 5, 15, 30]))
    weekly = []
    for _ in range(draw(st.integers(0, 3))):
        s, e = draw(ordered_pair())
        weekly.append(WeeklyWindow(draw(st.integers(0, 6)), s, e))
    # Bias some windows to the chosen weekday so slots are common.
    for _ in range(draw(st.integers(1, 2))):
        s, e = draw(ordered_pair())
        weekly.append(WeeklyWindow(d.weekday(), s, e))
    entries = []
    for _ in range(draw(st.integers(0, 4))):
        s, e = draw(ordered_pair())
        entries.append(
            AvailabilityEntry(
                draw(st.sampled_from([d, d, d + timedelta(days=1)])),
                s,
                e,
                draw(st.sampled_from(["blocked", "available"])),
            )
        )
    base = datetime(d.year, d.month, d.day, tzinfo=UTC)
    bookings = []
    for _ in range(draw(st.integers(0, 4))):
        start = base + timedelta(minutes=draw(st.integers(-720, 2160)))
        dur = draw(st.sampled_from([15, 30, 45, 60]))
        buf = draw(st.sampled_from([0, 15, 30]))
        end = start + timedelta(minutes=dur)
        bookings.append(
            BookingSpan(
                start,
                end,
                end + timedelta(minutes=buf),
                draw(st.sampled_from(["confirmed", "pending", "cancelled"])),
            )
        )
    now = base + timedelta(minutes=draw(st.integers(-2880, 2880)))
    return tz, d, duration, buffer, weekly, entries, bookings, now


def _local_window_utc(d, t, tz):
    """UTC instant for local wall clock time t on date d."""
    return datetime.combine(d, t, tzinfo=tz).astimezone(UTC)


@settings(max_examples=300, deadline=None)
@given(scenarios())
def test_generated_slots_are_valid(scn):
    tz, d, duration, buffer, weekly, entries, bookings, now = scn
    slots = compute_slots(
        tz=tz,
        local_date=d,
        duration_min=duration,
        buffer_min=buffer,
        weekly=weekly,
        entries=entries,
        bookings=bookings,
        now_utc=now,
    )

    windows = [
        (w.start, w.end) for w in weekly if w.weekday == d.weekday()
    ] + [(e.start, e.end) for e in entries if e.type == "available" and e.date == d]
    blocked = [
        (_local_window_utc(e.date, e.start, tz), _local_window_utc(e.date, e.end, tz))
        for e in entries
        if e.type == "blocked" and e.date == d
    ]
    live = [
        (b.start_utc, b.buffer_end_utc)
        for b in bookings
        if b.status in ("confirmed", "pending")
    ]

    assert slots == sorted(set(slots))
    dur = timedelta(minutes=duration)
    occupied = dur + timedelta(minutes=buffer)
    for s in slots:
        assert s.tzinfo is not None and s.utcoffset() == timedelta(0)
        # Req 3.6: not in the past.
        assert s >= now
        # Req 4.1/4.3/4.5: inside some window for the date, ending within it.
        local = s.astimezone(tz)
        assert local.date() == d
        ok = False
        for ws, we in windows:
            w_start = _local_window_utc(d, ws, tz)
            w_end = _local_window_utc(d, we, tz)
            if (
                ws <= local.time() < we
                and s >= w_start
                and s + dur <= w_end
            ):
                ok = True
                break
        assert ok, f"slot {s} outside every window {windows}"
        # Req 4.2: no overlap with blocked entries.
        for b_s, b_e in blocked:
            assert not (b_s < s + occupied and b_e > s)
        # Req 4.4/4.6: no overlap with live bookings.
        for l_s, l_e in live:
            assert not (l_s < s + occupied and l_e > s)
