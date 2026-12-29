"""Loads data for one service and calls the pure slot engine."""

from __future__ import annotations

from datetime import date, datetime, time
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
    service: dict,
    local_date: date,
    duration: int,
    now_utc: datetime,
) -> list[datetime]:
    """Return UTC slot starts for ``service`` on ``local_date`` (tenant tz)."""
    tenant_id = tenant["_id"] if "_id" in tenant else tenant["tenant_id"]
    tz = ZoneInfo(tenant["timezone"])
    provider_id = service.get("provider_id")

    # Weekly hours source: service, else provider, else none (Req 4.1).
    weekly = _windows(service.get("weekly_hours"))
    if not weekly and provider_id is not None:
        provider = await repos.scoped("services", tenant_id, "provider").get(provider_id)
        if provider:
            weekly = _windows(provider.get("weekly_hours"))
    if not weekly:
        # Available entries may still add windows, but the spec says no
        # weekly source means no slots.
        return []

    resource_id = provider_id if provider_id is not None else service["_id"]

    entries: list[AvailabilityEntry] = []
    key = "provider_id" if provider_id is not None else "service_id"
    docs = await repos.scoped("availability", tenant_id).list(
        [Cond(key, "=", resource_id), Cond("date", "=", local_date.isoformat())]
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
        [Cond("resource_id", "=", resource_id), Cond("status", "IN", ["confirmed", "pending"])]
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
        buffer_min=int(service.get("buffer_minutes", 0)),
        weekly=weekly,
        entries=entries,
        bookings=bookings,
        now_utc=now_utc,
    )
