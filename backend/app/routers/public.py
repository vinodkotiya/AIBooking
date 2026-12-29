"""Public (unauthenticated) endpoints. Tenant is resolved from the slug.

Requirements 1.3, 2.1, 3.1-3.4, 3.6, 9.6. Booking creation (POST) is added
in task 7.7 using the helpers below.
"""
from __future__ import annotations

from datetime import UTC, date, timedelta
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query

from app.db import Repositories, get_repos
from app.domain.models import BookingIn, Service
from app.domain.slot_loader import slots_for
from app.domain.timeutil import get_zone, to_local_iso, utc_now, utc_to_local
from app.ratelimit import rate_limit
from app.repo.booking_service import SlotTaken
from app.tenancy.repository import Cond

router = APIRouter(prefix="/api/public/tenants", tags=["public"])

# Fields never returned by listing/detail endpoints.
_HIDDEN_SERVICE_FIELDS = {
    "id", "tenant_id", "kind", "meeting_link", "location", "payment_url",
    "provider_id", "weekly_hours", "active",
}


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
    if doc is None or not doc.get("active"):
        raise HTTPException(status_code=404, detail="Service not found")
    return doc


def public_service(doc: dict[str, Any]) -> dict[str, Any]:
    """Public view of a service: no tenant_id, meeting link, location or payment URL."""
    data = Service.from_document(doc).model_dump(mode="json")
    out = {k: v for k, v in data.items() if k not in _HIDDEN_SERVICE_FIELDS}
    out["id"] = str(doc["_id"])
    return out


@router.get("/{slug}")
async def get_tenant(slug: str, repos: Repositories = Depends(get_repos)):
    tenant = await get_tenant_by_slug(repos, slug)
    return {
        "name": tenant["name"],
        "tenant_slug": tenant["tenant_slug"],
        "timezone": tenant["timezone"],
    }


@router.get("/{slug}/services")
async def list_services(slug: str, repos: Repositories = Depends(get_repos)):
    tenant = await get_tenant_by_slug(repos, slug)
    docs = await repos.scoped("services", tenant["_id"], "service").list(
        [Cond("active", "=", True)]
    )
    return [public_service(d) for d in docs]


@router.get("/{slug}/services/{service_id}")
async def get_service(
    slug: str, service_id: str, repos: Repositories = Depends(get_repos)
):
    tenant = await get_tenant_by_slug(repos, slug)
    return public_service(await get_active_service(repos, tenant["_id"], service_id))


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
    if duration not in service.get("durations", []):
        raise HTTPException(status_code=422, detail="Invalid duration for service")
    tz = get_zone(tenant["timezone"])
    starts = await slots_for(repos, tenant, service, date, duration, utc_now())
    return {
        "timezone": tenant["timezone"],
        "date": date.isoformat(),
        "duration": duration,
        "slots": [to_local_iso(s, tz) for s in starts],
    }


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
    if payload.duration not in service.get("durations", []):
        raise HTTPException(status_code=422, detail="Invalid duration for service")

    tz = get_zone(tenant["timezone"])
    start_utc = payload.start_datetime.astimezone(UTC)
    local_date = utc_to_local(start_utc, tz).date()
    slots = await slots_for(repos, tenant, service, local_date, payload.duration, utc_now())
    if start_utc not in slots:
        raise HTTPException(status_code=409, detail="Slot is no longer available")

    end_utc = start_utc + timedelta(minutes=payload.duration)
    buffer_end = end_utc + timedelta(minutes=service.get("buffer_minutes", 0))
    resource_id = service.get("provider_id") or service["_id"]
    prepay = service.get("booking_type") == "prepay"
    doc = {
        "tenant_id": tenant["_id"],
        "service_id": service["_id"],
        "resource_id": resource_id,
        "customer_name": payload.customer_name,
        "customer_email": payload.customer_email,
        "customer_phone": payload.customer_phone,
        "start_datetime": start_utc,
        "end_datetime": end_utc,
        "buffer_end_datetime": buffer_end,
        "status": "pending" if prepay else "confirmed",
        "payment_url": service.get("payment_url") if prepay else None,
        "created_at": utc_now(),
    }
    try:
        created = await repos.booking_service.create_booking(
            tenant["_id"], resource_id, doc, start_utc, buffer_end, utc_now()
        )
    except SlotTaken:
        raise HTTPException(status_code=409, detail="Slot is no longer available")
    new_id = created["_id"]

    online = service.get("session_type") == "online"
    return {
        "id": str(new_id),
        "service_id": str(service["_id"]),
        "service_name": service["name"],
        "start_datetime": to_local_iso(start_utc, tz),
        "end_datetime": to_local_iso(end_utc, tz),
        "timezone": tenant["timezone"],
        "duration": payload.duration,
        "status": doc["status"],
        "payment_url": doc["payment_url"],
        "session_type": service.get("session_type"),
        "meeting_link": (
            service.get("meeting_link") if online and doc["status"] == "confirmed" else None
        ),
        "location": None if online else service.get("location"),
    }