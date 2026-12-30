"""Pure slot engine. No I/O: callers load data and pass it in."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from app.domain.timeutil import ensure_utc, local_to_utc

LIVE_STATUSES = frozenset({"confirmed", "pending"})


@dataclass(frozen=True)
class WeeklyWindow:
    weekday: int  # 0 = Monday
    start: time  # local wall clock
    end: time


@dataclass(frozen=True)
class AvailabilityEntry:
    """Engine-level entry (distinct from the Pydantic model of the same name)."""

    date: date
    start: time
    end: time
    type: Literal["blocked", "available"]


@dataclass(frozen=True)
class BookingSpan:
    start_utc: datetime
    end_utc: datetime
    buffer_end_utc: datetime
    status: str


def compute_slots(
    *,
    tz: ZoneInfo,
    local_date: date,
    duration_min: int,
    buffer_min: int,
    weekly: list[WeeklyWindow],
    entries: list[AvailabilityEntry],
    bookings: list[BookingSpan],
    now_utc: datetime,
    step_min: int = 15,
) -> list[datetime]:
    """Return sorted, de-duplicated UTC start datetimes for ``local_date``."""
    if duration_min <= 0 or step_min <= 0:
        return []
    now = ensure_utc(now_utc)
    duration = timedelta(minutes=duration_min)
    occupied = duration + timedelta(minutes=max(buffer_min, 0))
    step = timedelta(minutes=step_min)

    # 1. Windows for the date: weekly hours plus "available" entries.
    windows: list[tuple[time, time]] = [
        (w.start, w.end) for w in weekly if w.weekday == local_date.weekday()
    ]
    windows += [
        (e.start, e.end)
        for e in entries
        if e.type == "available" and e.date == local_date
    ]

    # Blocked intervals in UTC.
    blocked: list[tuple[datetime, datetime]] = []
    for e in entries:
        if e.type != "blocked" or e.date != local_date:
            continue
        b_start = local_to_utc(e.date, e.start, tz)
        b_end = local_to_utc(e.date, e.end, tz)
        if b_start is not None and b_end is not None:
            blocked.append((b_start, b_end))

    live = [
        (ensure_utc(b.start_utc), ensure_utc(b.buffer_end_utc))
        for b in bookings
        if b.status in LIVE_STATUSES
    ]

    result: set[datetime] = set()
    for w_start, w_end in windows:
        start_utc = local_to_utc(local_date, w_start, tz)
        end_utc = local_to_utc(local_date, w_end, tz)
        if start_utc is None or end_utc is None or end_utc <= start_utc:
            continue
        cand = start_utc
        while cand + duration <= end_utc:
            occ_end = cand + occupied
            local_start = cand.astimezone(tz)
            local_end = (cand + duration).astimezone(tz)
            in_window = (
                local_start.date() == local_date
                and local_end.date() == local_date
                and local_start.time() >= w_start
                and local_end.time() <= w_end
            )
            if (
                in_window
                and cand >= now
                and not any(b_s < occ_end and b_e > cand for b_s, b_e in blocked)
                and not any(l_s < occ_end and l_e > cand for l_s, l_e in live)
            ):
                result.add(cand)
            cand += step
    return sorted(result)
