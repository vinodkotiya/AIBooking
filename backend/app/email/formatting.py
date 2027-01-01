"""Locale independent date and time formatting for emails."""

from __future__ import annotations

import re
from datetime import datetime

WEEKDAYS = (
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
)
MONTHS = (
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December",
)
_NUMERIC_TZ = re.compile(r"^([+-])(\d{2})(\d{2})?$")


def long_date(d: datetime) -> str:
    """`Thursday, 22 January 2026`."""
    return f"{WEEKDAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]} {d.year}"


def short_date(d: datetime) -> str:
    """`Thu 22 Jan`."""
    return f"{WEEKDAYS[d.weekday()][:3]} {d.day} {MONTHS[d.month - 1][:3]}"


def clock(d: datetime) -> str:
    """`10:00 AM` (12-hour, no leading zero)."""
    hour = d.hour % 12 or 12
    return f"{hour}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"


def tz_abbrev(d: datetime) -> str:
    name = d.tzname() or "UTC"
    m = _NUMERIC_TZ.match(name)
    if m:
        return f"UTC{m.group(1)}{m.group(2)}:{m.group(3) or '00'}"
    return name


def time_range(start: datetime, end: datetime) -> str:
    """`10:00 AM – 10:30 AM (PST)`."""
    return f"{clock(start)} – {clock(end)} ({tz_abbrev(start)})"
