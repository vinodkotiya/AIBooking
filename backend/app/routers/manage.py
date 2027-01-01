"""Public manage endpoints: the booking token in the URL is the only credential.

Every invalid token (malformed, unknown, expired, mismatched) gets the same 404 body.
Responses are built from allowlists and carry ``Cache-Control: no-store``.
"""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, field_validator

from app.config import get_settings
from app.db import Repositories, get_repos
from app.domain.manage_rules import ManageState, booking_ref, evaluate, mask_email
from app.domain.slot_loader import available_dates, slots_for
from app.domain.timeutil import ensure_utc, get_zone, to_local_iso, utc_now, utc_to_local
from app.domain.validation import is_https_url
from app.email.formatting import tz_abbrev
from app.email.ics import IcsEvent, build_ics
from app.email.links import CalendarEvent, book_again_url, calendar_links, manage_url, map_url
from app.email.notify import schedule_booking_email
from app.ratelimit import manage_rate_limit
from app.repo.booking_service import (
    AlreadyCancelled,
    BookingNotFound,
    NotReschedulable,
    RescheduleConflict,
)
from app.repo.codec import from_item
from app.repo.manage_tokens import ManageTokens, ResolvedBooking
from app.routers.public import _tenant_timezone, get_active_provider, get_active_service

logger = logging.getLogger(__name__)

DEFAULT_CUTOFF_HOURS = 24


NO_STORE = {"Cache-Control": "no-store"}


async def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/api/public/manage",
    tags=["manage"],
    dependencies=[Depends(manage_rate_limit), Depends(_no_store)],
)


class RescheduleIn(BaseModel):
    start_datetime: datetime

    @field_validator("start_datetime")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None or v.utcoffset() is None:
            raise ValueError("start_datetime must include a UTC offset")
        return v


# ----------------------------------------------------------------- helpers


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Booking not found", headers=NO_STORE)


class _Ctx:
    """Everything one request needs, loaded from a resolved token."""

    def __init__(
        self,
        token: str,
        resolved: ResolvedBooking,
        tenant: dict,
        service: dict | None,
        provider: dict | None,
        service_ok: bool,
    ) -> None:
        self.token = token
        self.resolved = resolved
        self.booking = resolved.booking
        self.tenant = tenant
        self.tenant_id: ObjectId = tenant["_id"]
        self.service = service
        self.provider = provider
        self.service_ok = service_ok


async def _load_ctx(repos: Repositories, token: str, booking_override: dict | None = None) -> _Ctx:
    resolved = await ManageTokens(repos).resolve(token, utc_now())
    if resolved is None:
        raise _not_found()
    tid = resolved.tenant_id
    from azure.cosmos.exceptions import CosmosResourceNotFoundError

    try:
        raw_tenant = await repos.tenants.read_item(tid, tid)
    except CosmosResourceNotFoundError:
        raise _not_found()
    if not ObjectId.is_valid(tid):
        raise _not_found()
    tenant = {**from_item(raw_tenant), "_id": ObjectId(tid)}
    tenant["timezone"] = _tenant_timezone(tenant)
    booking = booking_override or resolved.booking
    service = provider = None
    service_ok = False
    sid, pid = booking.get("service_id"), booking.get("provider_id")
    if sid is not None:
        service = await repos.scoped("services", tenant["_id"], "service").get(sid)
    if pid is not None:
        provider = await repos.scoped("services", tenant["_id"], "provider").get(pid)
    if service is not None and provider is not None:
        service_ok = bool(service.get("active")) and bool(provider.get("active"))
    return _Ctx(token, resolved, tenant, service, provider, service_ok)


def _cutoff(tenant: dict) -> int:
    v = tenant.get("cancellation_cutoff_hours")
    return v if isinstance(v, int) and not isinstance(v, bool) else DEFAULT_CUTOFF_HOURS


def _state(ctx: _Ctx, booking: dict | None = None, now: datetime | None = None) -> ManageState:
    b = booking or ctx.booking
    return evaluate(
        b.get("status"),
        ensure_utc(b["start_datetime"]),
        _cutoff(ctx.tenant),
        now or utc_now(),
        ctx.service_ok,
    )


def _reason_detail(reason: str | None, cutoff_hours: int) -> str:
    if reason == "cancelled":
        return "Booking is already cancelled"
    if reason == "past":
        return "Booking has already started"
    if reason == "cutoff":
        return f"Changes are not allowed within {cutoff_hours} hours of the start"
    if reason == "unavailable":
        return "This booking can't be rescheduled online"
    return "Booking can't be changed"


def _is_online(ctx: _Ctx) -> bool:
    return bool(ctx.service) and ctx.service.get("session_type") == "online"


def _end_of(booking: dict) -> datetime:
    end = booking.get("end_datetime")
    if isinstance(end, datetime):
        return ensure_utc(end)
    return ensure_utc(booking["start_datetime"]) + timedelta(
        minutes=int(booking.get("duration_minutes") or 0)
    )


def _calendar_links(ctx: _Ctx, booking: dict) -> dict[str, str] | None:
    if booking.get("status") == "cancelled":
        return None
    base = get_settings().public_base_url_clean
    m_url = manage_url(base, ctx.token)
    ev = CalendarEvent(
        title=(ctx.service or {}).get("name") or "Appointment",
        start=ensure_utc(booking["start_datetime"]),
        end=_end_of(booking),
        location=_event_location_for(ctx, booking),
        description=f"Manage your booking: {m_url}",
    )
    return calendar_links(base, ctx.token, ev)


def _event_location_for(ctx: _Ctx, booking: dict) -> str:
    if not ctx.service:
        return ""
    if _is_online(ctx):
        return (ctx.service.get("meeting_link") or "") if booking.get("status") == "confirmed" else ""
    return ctx.service.get("location") or ""


def _details(ctx: _Ctx, booking: dict | None = None) -> dict[str, Any]:
    b = booking or ctx.booking
    tenant, service, provider = ctx.tenant, ctx.service or {}, ctx.provider or {}
    tz = get_zone(tenant["timezone"])
    start = utc_to_local(b["start_datetime"], tz)
    end = utc_to_local(_end_of(b), tz)
    state = _state(ctx, b)
    online = service.get("session_type") == "online"
    status = str(getattr(b.get("status"), "value", b.get("status")))
    hide = bool(b.get("hide_price", False))
    price = b.get("price")
    price_str = None
    if price is not None and not hide:
        try:
            price_str = f"{Decimal(str(price)):.2f}"
        except Exception:
            price_str = None
    address = "" if online else (service.get("location") or "")
    pay = b.get("payment_url")
    slug = tenant.get("tenant_slug") or ""
    logo = tenant.get("logo_url")
    return {
        "booking_ref": booking_ref(b.get("_id")),
        "status": status,
        "start_datetime": start.isoformat(),
        "end_datetime": end.isoformat(),
        "timezone": tenant["timezone"],
        "timezone_abbr": tz_abbrev(start),
        "duration_minutes": int(b.get("duration_minutes") or 0),
        "service_name": service.get("name") or "",
        "provider_name": provider.get("name") or "",
        "session_type": service.get("session_type"),
        "location": address or None,
        "map_url": map_url(address) if address else None,
        "meeting_link": (service.get("meeting_link") or None)
        if online and status == "confirmed"
        else None,
        "price": price_str,
        "hide_price": hide,
        "currency": b.get("currency") or tenant.get("currency") or "CAD",
        "payment_url": pay if status == "pending" and is_https_url(pay) else None,
        "customer_name": b.get("customer_name") or "",
        "customer_email_masked": mask_email(str(b.get("customer_email") or "")),
        "tenant": {
            "name": tenant.get("name") or slug,
            "slug": slug,
            "logo_url": logo if is_https_url(logo) else None,
            "theme": tenant.get("theme") or "neutral",
            "business_phone": tenant.get("business_phone") or None,
            "business_email": tenant.get("business_email") or None,
            "provider_label": tenant.get("provider_label") or "Provider",
        },
        "cutoff_hours": _cutoff(tenant),
        "can_cancel": state.can_cancel,
        "can_reschedule": state.can_reschedule,
        "reason": state.reason,
        "reschedule_count": int(b.get("reschedule_count") or 0),
        "calendar_links": _calendar_links(ctx, b),
        "book_again_path": f"/book/{slug}",
    }


def _require_reschedulable(ctx: _Ctx) -> None:
    state = _state(ctx)
    if not state.can_reschedule:
        raise HTTPException(
            status_code=409, detail=_reason_detail(state.reason, _cutoff(ctx.tenant)), headers=NO_STORE
        )


# ------------------------------------------------------------------ routes


@router.get("/{token}")
async def get_manage(token: str, repos: Repositories = Depends(get_repos)):
    ctx = await _load_ctx(repos, token)
    return _details(ctx)


@router.get("/{token}/calendar.ics")
async def get_ics(token: str, repos: Repositories = Depends(get_repos)):
    ctx = await _load_ctx(repos, token)
    b = ctx.booking
    base = get_settings().public_base_url_clean
    service_name = (ctx.service or {}).get("name") or "Appointment"
    tenant_name = ctx.tenant.get("name") or ""
    status = str(getattr(b.get("status"), "value", b.get("status")))
    ev = IcsEvent(
        booking_id=str(b.get("_id")),
        host=urlparse(base).hostname or "localhost",
        start=ensure_utc(b["start_datetime"]),
        end=_end_of(b),
        summary=f"{service_name} - {tenant_name}" if tenant_name else service_name,
        location=_event_location_for(ctx, b),
        description=f"Manage your booking: {manage_url(base, token)}",
        status=status,
        reschedule_count=int(b.get("reschedule_count") or 0),
        now=utc_now(),
    )
    ref = booking_ref(b.get("_id"))
    return Response(
        content=build_ics(ev).encode("utf-8"),
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="booking-{ref}.ics"',
            "Cache-Control": "no-store",  # explicit Response bypasses the _no_store dependency
        },
    )


@router.post("/{token}/cancel")
async def cancel(token: str, repos: Repositories = Depends(get_repos)):
    ctx = await _load_ctx(repos, token)
    for attempt in (0, 1):
        state = _state(ctx)
        if not state.can_cancel:
            raise HTTPException(
                status_code=409, detail=_reason_detail(state.reason, _cutoff(ctx.tenant)), headers=NO_STORE
            )
        try:
            updated = await repos.booking_service.cancel_booking(
                ctx.tenant_id, ctx.booking["_id"]
            )
        except BookingNotFound:
            raise _not_found()
        except AlreadyCancelled:
            if attempt == 1:
                raise HTTPException(status_code=409, detail="Booking is already cancelled", headers=NO_STORE)
            # A concurrent change (e.g. a reschedule) may have moved the etag: re-read once.
            ctx = await _load_ctx(repos, token)
            continue
        schedule_booking_email(repos, ctx.tenant_id, updated, "cancelled")
        return _details(ctx, updated)
    raise HTTPException(status_code=409, detail="Booking is already cancelled", headers=NO_STORE)  # pragma: no cover


@router.get("/{token}/available-dates")
async def get_dates(
    token: str,
    from_: date | None = Query(None, alias="from"),
    days: int = Query(28, ge=1, le=60),
    repos: Repositories = Depends(get_repos),
):
    ctx = await _load_ctx(repos, token)
    _require_reschedulable(ctx)
    tz = get_zone(ctx.tenant["timezone"])
    now = utc_now()
    start = from_ or utc_to_local(now, tz).date()
    dates = await available_dates(
        repos,
        ctx.tenant,
        ctx.provider,
        start,
        days,
        int(ctx.booking.get("duration_minutes") or 0),
        now,
    )
    return {"timezone": ctx.tenant["timezone"], "dates": [d.isoformat() for d in dates]}


@router.get("/{token}/slots")
async def get_slots(
    token: str,
    date: date = Query(...),
    repos: Repositories = Depends(get_repos),
):
    ctx = await _load_ctx(repos, token)
    _require_reschedulable(ctx)
    tz = get_zone(ctx.tenant["timezone"])
    duration = int(ctx.booking.get("duration_minutes") or 0)
    starts = await slots_for(repos, ctx.tenant, ctx.provider, date, duration, utc_now())
    return {
        "timezone": ctx.tenant["timezone"],
        "date": date.isoformat(),
        "duration": duration,
        "slots": [to_local_iso(s, tz) for s in starts],
    }


@router.post("/{token}/reschedule")
async def reschedule(
    token: str, payload: RescheduleIn, repos: Repositories = Depends(get_repos)
):
    ctx = await _load_ctx(repos, token)
    _require_reschedulable(ctx)
    # Re-validate service/provider through the public helpers (404 if inactive/invalid).
    try:
        await get_active_service(repos, ctx.tenant_id, str(ctx.booking["service_id"]))
        provider = await get_active_provider(repos, ctx.tenant_id, ctx.booking["provider_id"])
    except HTTPException:
        raise HTTPException(
            status_code=409, detail=_reason_detail("unavailable", _cutoff(ctx.tenant)), headers=NO_STORE
        )
    tz = get_zone(ctx.tenant["timezone"])
    duration = int(ctx.booking.get("duration_minutes") or 0)
    new_start = payload.start_datetime.astimezone(UTC)
    now = utc_now()
    local_date = utc_to_local(new_start, tz).date()
    offered = await slots_for(repos, ctx.tenant, provider, local_date, duration, now)
    if new_start not in offered:
        raise HTTPException(status_code=409, detail="That time was just taken", headers=NO_STORE)
    new_end = new_start + timedelta(minutes=duration)
    buffer_end = new_end + timedelta(minutes=int(provider.get("buffer_minutes") or 0))
    try:
        updated = await repos.booking_service.reschedule_booking(
            ctx.tenant_id, ctx.booking["_id"], provider["_id"], new_start, new_end, buffer_end, now
        )
    except RescheduleConflict:
        raise HTTPException(status_code=409, detail="That time was just taken", headers=NO_STORE)
    except NotReschedulable:
        raise HTTPException(status_code=409, detail="Booking is already cancelled", headers=NO_STORE)
    except BookingNotFound:
        raise _not_found()
    schedule_booking_email(repos, ctx.tenant_id, updated, "rescheduled")
    return _details(ctx, updated)
