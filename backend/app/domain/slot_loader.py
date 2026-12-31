"""Loads data for one provider and calls the pure slot engine."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.slots import (
    AvailabilityEntry,
    BookingSpan,
    WeeklyWindow,
    compute_slots,
)
from app.domain.timeutil import ensure_utc
from app.tenancy.repository import Cond


def _as_time(value: Any) -> time:
    if isinstance(value, time):
        return value
    return time.fromisoformat(value)


def _as_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def _windows(raw: list[dict] | None) -> list[WeeklyWindow]:
    return [
        WeeklyWindow(int(w["weekday"]), _as_time(w["start"]), _as_time(w["end"]))
        for w in (raw or [])
    ]


async def slots_for(
    repos: Any,
    tenant: dict,
    provider: dict,
    local_date: date,
    duration: int,
    now_utc: datetime,
) -> list[datetime]:
    """Return UTC slot starts for ``provider`` on ``local_date`` (tenant tz).

    Weekly hours and buffer come from the provider; availability entries and
    bookings are filtered by ``provider_id``. No weekly hours means no slots.
    """
    tenant_id = tenant["_id"] if "_id" in tenant else tenant["tenant_id"]
    tz = ZoneInfo(tenant["timezone"])
    provider_id = provider["_id"]

    weekly = _windows(provider.get("weekly_hours"))
    if not weekly:
        return []

    entries: list[AvailabilityEntry] = []
    docs = await repos.scoped("availability", tenant_id).list(
        [Cond("provider_id", "=", provider_id), Cond("date", "=", local_date.isoformat())]
    )
    for doc in docs:
        entries.append(
            AvailabilityEntry(
                date=_as_date(doc["date"]),
                start=_as_time(doc["start_time"]),
                end=_as_time(doc["end_time"]),
                type=doc["type"],
            )
        )

    bookings: list[BookingSpan] = []
    docs = await repos.scoped("bookings", tenant_id).list(
        [Cond("provider_id", "=", provider_id), Cond("status", "IN", ["confirmed", "pending"])]
    )
    for doc in docs:
        start = ensure_utc(doc["start_datetime"])
        end = ensure_utc(doc["end_datetime"])
        buffer_end = ensure_utc(doc.get("buffer_end_datetime") or end)
        bookings.append(BookingSpan(start, end, buffer_end, doc["status"]))

    return compute_slots(
        tz=tz,
        local_date=local_date,
        duration_min=duration,
        buffer_min=int(provider.get("buffer_minutes", 0)),
        weekly=weekly,
        entries=entries,
        bookings=bookings,
        now_utc=now_utc,
    )


async def available_dates(
    repos: Any,
    tenant: dict,
    provider: dict,
    start: date,
    days: int,
    duration: int,
    now_utc: datetime,
) -> list[date]:
    """Return ascending local dates in ``[start, start + days)`` that have slots."""
    out: list[date] = []
    for i in range(days):
        d = start + timedelta(days=i)
        if await slots_for(repos, tenant, provider, d, duration, now_utc):
            out.append(d)
    return out
