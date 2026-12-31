"""Group provider weekly hours into availability summaries (pure)."""
from __future__ import annotations

from datetime import datetime, time
from typing import Any


def _parse_time(value: Any) -> time | None:
    if isinstance(value, datetime):
        return value.time()
    if isinstance(value, time):
        return value
    if isinstance(value, str):
        for fmt in ("%H:%M", "%H:%M:%S"):
            try:
                return datetime.strptime(value.strip(), fmt).time()
            except ValueError:
                continue
    return None


def group_availability(weekly_hours: list[dict]) -> list[dict]:
    """Return [{'days': [int], 'start': 'HH:MM', 'end': 'HH:MM'}].

    One group per distinct (start, end); days ascending and unique; sorted by
    (first day, start). Invalid entries are skipped.
    """
    groups: dict[tuple[str, str], set[int]] = {}
    for entry in weekly_hours or []:
        try:
            weekday = entry["weekday"]
            start = _parse_time(entry["start"])
            end = _parse_time(entry["end"])
        except (KeyError, TypeError):
            continue
        if isinstance(weekday, bool) or not isinstance(weekday, int) or not 0 <= weekday <= 6:
            continue
        if start is None or end is None or end <= start:
            continue
        key = (start.strftime("%H:%M"), end.strftime("%H:%M"))
        groups.setdefault(key, set()).add(weekday)
    result = [
        {"days": sorted(days), "start": s, "end": e} for (s, e), days in groups.items()
    ]
    result.sort(key=lambda g: (g["days"][0], g["start"], g["end"]))
    return result
