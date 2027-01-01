"""Public (unauthenticated) endpoints. Tenant is resolved from the slug.

Catalog: tenant, visible providers, services of a provider, slots for a service.
Responses are built from key allowlists (no buffer, weekly hours, payment_url,
tenant_id, schema_version, meeting_link, location).
"""
from __future__ import annotations

import logging
from datetime import UTC, date, timedelta
from decimal import Decimal
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query

from app.db import Repositories, get_repos
from app.domain.availability import group_availability
from app.domain.models import BookingIn, Provider, Service
from app.domain.schema import (
    SCHEMA_VERSION,
    booking_outcome,
    sort_providers,
    visible_providers,
)
from app.domain.slot_loader import available_dates, slots_for
from app.domain.timeutil import get_zone, to_local_iso, utc_now, utc_to_local
from app.config import get_settings
from app.domain.manage_rules import booking_ref
from app.email.links import CalendarEvent
from app.email.links import calendar_links as build_calendar_links
from app.email.links import manage_url as build_manage_url
from app.email.notify import schedule_booking_email
from app.repo.manage_tokens import ManageTokens, expiry_for, hash_token
from app.ratelimit import rate_limit
from app.repo.provider_counter import increment_booking_count
from app.repo.booking_service import SlotTaken
from app.tenancy.repository import Cond, parse_or_skip

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/public/tenants", tags=["public"])

_SERVICE_KEYS = (
    "name", "description", "image_url", "session_type", "booking_type", "duration_prices",
)


async def get_tenant_by_slug(repos: Repositories, slug: str) -> dict:
    tenant = await repos.registry_lookup.find_tenant_by_slug(slug)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return tenant


async def get_active_service(
    repos: Repositories, tenant_id: ObjectId, service_id: str
) -> dict:
    if not ObjectId.is_valid(service_id):
        raise HTTPException(status_code=404, detail="Service not found")
    doc = await repos.scoped("services", tenant_id, "service").get(ObjectId(service_id))
    if doc is None or not doc.get("active") or parse_or_skip(Service, doc) is None:
        raise HTTPException(status_code=404, detail="Service not found")
    return doc


async def get_active_provider(
    repos: Repositories, tenant_id: ObjectId, provider_id: Any
) -> dict:
    pid = provider_id if isinstance(provider_id, ObjectId) else (
        ObjectId(provider_id) if ObjectId.is_valid(str(provider_id)) else None
    )
    doc = (
        await repos.scoped("services", tenant_id, "provider").get(pid)
        if pid is not None
        else None
    )
    if doc is None or not doc.get("active") or parse_or_skip(Provider, doc) is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    return doc


def _public_duration_prices(dps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """[{duration_minutes, hide_price, price}]; price is None when hide_price is true."""
    out: list[dict[str, Any]] = []
    for dp in dps:
        hidden = bool(dp.get("hide_price", False))
        out.append(
            {
                "duration_minutes": dp["duration_minutes"],
                "hide_price": hidden,
                "price": None if hidden else str(dp["price"]),
            }
        )
    return out


def _public_service(doc: dict[str, Any]) -> dict[str, Any]:
    data = Service.from_document(doc).model_dump(mode="json")
    out = {k: data.get(k) for k in _SERVICE_KEYS}
    out["duration_prices"] = _public_duration_prices(data.get("duration_prices") or [])
    out["id"] = str(doc["_id"])
    return out


def _safe_availability(doc: dict[str, Any]) -> list:
    try:
        return group_availability(doc.get("weekly_hours") or [])
    except Exception:
        logger.warning("Malformed weekly_hours for provider %s", doc.get("_id"), exc_info=True)
        return []


def _tenant_timezone(tenant: dict[str, Any]) -> str:
    tz = tenant.get("timezone")
    if not tz:
        logger.warning("Tenant %s has no timezone; defaulting to UTC", tenant.get("_id"))
        return "UTC"
    return tz


def _count(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return 0


def _public_provider(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "name": doc.get("name") or "",
        "image_url": doc.get("image_url"),
        "description": doc.get("description") or "",
        "availability": _safe_availability(doc),
        "booking_count": _count(doc.get("booking_count")),
    }


@router.get("/{slug}")
async def get_tenant(slug: str, repos: Repositories = Depends(get_repos)):
    tenant = await get_tenant_by_slug(repos, slug)
    if not tenant.get("name"):
        logger.warning("Tenant %s has no name; using slug", tenant.get("_id"))
    return {
        "name": tenant.get("name") or tenant.get("tenant_slug") or slug,
        "tenant_slug": tenant.get("tenant_slug") or slug,
        "timezone": _tenant_timezone(tenant),
        "currency": tenant.get("currency") or "CAD",
        "theme": tenant.get("theme") or "neutral",
        "provider_label": tenant.get("provider_label") or "Provider",
        "logo_url": tenant.get("logo_url"),
    }


@router.get("/{slug}/providers")
async def list_providers(slug: str, repos: Repositories = Depends(get_repos)):
    tenant = await get_tenant_by_slug(repos, slug)
    active = [Cond("active", "=", True)]
    providers = [
        d
        for d in await repos.scoped("services", tenant["_id"], "provider").list(active)
        if parse_or_skip(Provider, d) is not None
    ]
    services = [
        d
        for d in await repos.scoped("services", tenant["_id"], "service").list(active)
        if parse_or_skip(Service, d) is not None
    ]
    return [
        _public_provider(p) for p in sort_providers(visible_providers(providers, services))
    ]


@router.get("/{slug}/providers/{provider_id}/services")
async def list_provider_services(
    slug: str, provider_id: str, repos: Repositories = Depends(get_repos)
):
    tenant = await get_tenant_by_slug(repos, slug)
    provider = await get_active_provider(repos, tenant["_id"], provider_id)
    docs = await repos.scoped("services", tenant["_id"], "service").list(
        [Cond("provider_id", "=", provider["_id"]), Cond("active", "=", True)]
    )
    return [_public_service(d) for d in docs if parse_or_skip(Service, d) is not None]


@router.get("/{slug}/services/{service_id}/slots", dependencies=[Depends(rate_limit)])
async def get_slots(
    slug: str,
    service_id: str,
    date: date = Query(...),
    duration: int = Query(...),
    repos: Repositories = Depends(get_repos),
):
    tenant = await get_tenant_by_slug(repos, slug)
    service = await get_active_service(repos, tenant["_id"], service_id)
    provider = await get_active_provider(repos, tenant["_id"], service.get("provider_id"))
    offered = [dp["duration_minutes"] for dp in service.get("duration_prices", [])]
    if duration not in offered:
        raise HTTPException(status_code=422, detail="Invalid duration for service")
    tenant = {**tenant, "timezone": _tenant_timezone(tenant)}
    tz = get_zone(tenant["timezone"])
    starts = await slots_for(repos, tenant, provider, date, duration, utc_now())
    return {
        "timezone": tenant["timezone"],
        "date": date.isoformat(),
        "duration": duration,
        "slots": [to_local_iso(s, tz) for s in starts],
    }


@router.get(
    "/{slug}/services/{service_id}/available-dates", dependencies=[Depends(rate_limit)]
)
async def get_available_dates(
    slug: str,
    service_id: str,
    duration: int = Query(...),
    from_: date | None = Query(None, alias="from"),
    days: int = Query(28, ge=1, le=60),
    repos: Repositories = Depends(get_repos),
):
    tenant = await get_tenant_by_slug(repos, slug)
    service = await get_active_service(repos, tenant["_id"], service_id)
    provider = await get_active_provider(repos, tenant["_id"], service.get("provider_id"))
    offered = [dp["duration_minutes"] for dp in service.get("duration_prices", [])]
    if duration not in offered:
        raise HTTPException(status_code=422, detail="Invalid duration for service")
    tenant = {**tenant, "timezone": _tenant_timezone(tenant)}
    tz = get_zone(tenant["timezone"])
    now = utc_now()
    start = from_ or utc_to_local(now, tz).date()
    dates = await available_dates(repos, tenant, provider, start, days, duration, now)
    return {"timezone": tenant["timezone"], "dates": [d.isoformat() for d in dates]}


@router.post(
    "/{slug}/bookings",
    status_code=201,
    dependencies=[Depends(rate_limit)],
)
async def create_booking(
    slug: str,
    payload: BookingIn,
    repos: Repositories = Depends(get_repos),
):
    tenant = await get_tenant_by_slug(repos, slug)
    service = await get_active_service(repos, tenant["_id"], str(payload.service_id))
    provider = await get_active_provider(repos, tenant["_id"], service.get("provider_id"))
    if provider["_id"] != payload.provider_id:
        raise HTTPException(status_code=404, detail="Service not found")

    entry = next(
        (
            dp
            for dp in service.get("duration_prices", [])
            if dp.get("duration_minutes") == payload.duration
        ),
        None,
    )
    if entry is None:
        raise HTTPException(status_code=422, detail="Invalid duration for service")
    price = Decimal(str(entry["price"]))
    hide_price = bool(entry.get("hide_price", False))

    tenant = {**tenant, "timezone": _tenant_timezone(tenant)}
    tz = get_zone(tenant["timezone"])
    start_utc = payload.start_datetime.astimezone(UTC)
    local_date = utc_to_local(start_utc, tz).date()
    slots = await slots_for(repos, tenant, provider, local_date, payload.duration, utc_now())
    if start_utc not in slots:
        raise HTTPException(status_code=409, detail="Slot is no longer available")

    end_utc = start_utc + timedelta(minutes=payload.duration)
    buffer_end = end_utc + timedelta(minutes=provider.get("buffer_minutes", 0))
    status, payment_url = booking_outcome(
        service.get("booking_type"), price, service.get("payment_url")
    )
    currency = tenant.get("currency") or "CAD"
    booking_id = ObjectId()
    manage_tokens = ManageTokens(repos)
    manage_token: str | None = None
    try:
        manage_token = await manage_tokens.issue(tenant["_id"], booking_id)
    except Exception as exc:
        logger.error("Manage token registry write failed: %s", type(exc).__name__)
        manage_token = None
    doc = {
        "_id": booking_id,
        "tenant_id": tenant["_id"],
        "provider_id": provider["_id"],
        "service_id": service["_id"],
        "duration_minutes": payload.duration,
        "price": price,
        "currency": currency,
        "schema_version": SCHEMA_VERSION,
        "customer_name": payload.customer_name,
        "customer_email": payload.customer_email,
        "customer_phone": payload.customer_phone,
        "start_datetime": start_utc,
        "end_datetime": end_utc,
        "buffer_end_datetime": buffer_end,
        "status": status,
        "payment_url": payment_url,
        "hide_price": hide_price,
        "created_at": utc_now(),
        "manage_expires_at": expiry_for(end_utc),
        "reschedule_count": 0,
    }
    if manage_token:
        doc["manage_token_hash"] = hash_token(manage_token)
    try:
        created = await repos.booking_service.create_booking(
            tenant["_id"], provider["_id"], doc, start_utc, buffer_end, utc_now()
        )
    except SlotTaken:
        if manage_token:
            await manage_tokens.delete(manage_token)
        raise HTTPException(status_code=409, detail="Slot is no longer available")
    except BaseException:
        if manage_token:
            await manage_tokens.delete(manage_token)
        raise

    try:
        await increment_booking_count(repos, tenant["_id"], provider["_id"])
    except Exception:
        logger.exception("Could not increment booking_count for provider %s", provider["_id"])
    schedule_booking_email(repos, tenant["_id"], created, "created", manage_token=manage_token)

    online = service.get("session_type") == "online"
    base = get_settings().public_base_url_clean
    manage_link: str | None = None
    cal_links: dict[str, str] | None = None
    if manage_token:
        manage_link = build_manage_url(base, manage_token)
        try:
            cal_links = build_calendar_links(
                base,
                manage_token,
                CalendarEvent(
                    title=service["name"],
                    start=start_utc,
                    end=end_utc,
                    location=(None if online else service.get("location")) or "",
                    description=f"Manage your booking: {manage_link}",
                ),
            )
        except Exception as exc:
            logger.error("Calendar links failed: %s", type(exc).__name__)
    return {
        "manage_token": manage_token,
        "manage_url": manage_link,
        "booking_ref": booking_ref(created["_id"]),
        "customer_email": payload.customer_email,
        "calendar_links": cal_links,
        "id": str(created["_id"]),
        "provider_id": str(provider["_id"]),
        "provider_name": provider.get("name"),
        "service_id": str(service["_id"]),
        "service_name": service["name"],
        "start_datetime": to_local_iso(start_utc, tz),
        "end_datetime": to_local_iso(end_utc, tz),
        "timezone": tenant["timezone"],
        "duration": payload.duration,
        "duration_minutes": payload.duration,
        "price": None if hide_price else str(price),
        "hide_price": hide_price,
        "currency": currency,
        "status": status,
        "payment_url": payment_url,
        "pay_later_url": (
            service.get("payment_url") or None
            if service.get("booking_type") == "free"
            else None
        ),
        "session_type": service.get("session_type"),
        "meeting_link": (
            service.get("meeting_link") if online and status == "confirmed" else None
        ),
        "location": None if online else service.get("location"),
    }