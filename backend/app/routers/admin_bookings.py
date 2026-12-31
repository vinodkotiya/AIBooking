"""Admin booking management: list with status filter, cancel (Req 13.1, 13.3-13.6, 9.4)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from azure.cosmos.exceptions import CosmosResourceNotFoundError
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import Repositories, get_repos
from app.repo.booking_service import (
    AlreadyCancelled,
    AlreadyConfirmed,
    BookingNotFound,
    CancelledNotConfirmable,
    CancelledNotRemindable,
    RemindTooSoon,
)
from app.email.notify import schedule_booking_email
from app.tenancy.repository import Cond

router = APIRouter(prefix="/api/admin/bookings", tags=["admin-bookings"])


def _local_iso(dt: datetime, tz: ZoneInfo) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz).isoformat()


async def _tenant_tz_name(admin: AdminContext, repos: Repositories) -> str:
    tid = str(admin.tenant_id)
    try:
        tenant = await repos.tenants.read_item(tid, tid)
    except CosmosResourceNotFoundError:
        raise HTTPException(404, "Tenant not found")
    return tenant["timezone"]


def _oid_str(value) -> str | None:
    return str(value) if value is not None else None


def _serialize(
    doc: dict,
    service: dict | None,
    provider: dict | None,
    tz: ZoneInfo,
) -> dict:
    price = doc.get("price")
    return {
        "id": str(doc["_id"]),
        "provider_id": _oid_str(doc.get("provider_id")),
        "provider_name": provider.get("name") if provider else None,
        "service_id": str(doc["service_id"]),
        "service_name": service.get("name") if service else None,
        "duration_minutes": doc.get("duration_minutes"),
        "price": str(price) if price is not None else None,
        "currency": doc.get("currency"),
        "booking_type": service.get("booking_type") if service else None,
        "customer_name": doc.get("customer_name"),
        "customer_email": doc.get("customer_email"),
        "customer_phone": doc.get("customer_phone"),
        "start_datetime": _local_iso(doc["start_datetime"], tz),
        "end_datetime": _local_iso(doc["end_datetime"], tz),
        "status": doc.get("status"),
    }


@router.get("")
async def list_bookings(
    status: Literal["confirmed", "cancelled", "pending"] | None = None,  # else 422
    provider_id: str | None = None,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    tz_name = await _tenant_tz_name(admin, repos)
    tz = ZoneInfo(tz_name)

    where = []
    if status:
        where.append(Cond("status", "=", status))
    if provider_id is not None:
        if not ObjectId.is_valid(provider_id):
            return {"timezone": tz_name, "bookings": []}
        where.append(Cond("provider_id", "=", ObjectId(provider_id)))

    repo = repos.scoped("bookings", admin.tenant_id)  # current-only: skips legacy rows
    docs = await repo.list(where, order_by=("start_datetime", "DESC"))

    services = await _bulk(repos.scoped("services", admin.tenant_id, kind="service"),
                           {d["service_id"] for d in docs})
    providers = await _bulk(repos.scoped("services", admin.tenant_id, kind="provider"),
                            {d["provider_id"] for d in docs if d.get("provider_id")})

    return {
        "timezone": tz_name,
        "bookings": [
            _serialize(d, services.get(d["service_id"]), providers.get(d.get("provider_id")), tz)
            for d in docs
        ],
    }


async def _bulk(repo, ids: set) -> dict:
    """Fetch documents by id in one query (inactive included); missing ids are absent."""
    if not ids:
        return {}
    return {x["_id"]: x for x in await repo.list([Cond("_id", "IN", list(ids))])}


@router.post("/{booking_id}/cancel")
async def cancel_booking(
    booking_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    if not ObjectId.is_valid(booking_id):
        raise HTTPException(404, "Booking not found")
    oid = ObjectId(booking_id)

    try:
        updated = await repos.booking_service.cancel_booking(admin.tenant_id, oid)
    except BookingNotFound:
        raise HTTPException(404, "Booking not found")
    except AlreadyCancelled:
        raise HTTPException(409, "Booking already cancelled")

    schedule_booking_email(repos, admin.tenant_id, updated, "cancelled")
    return await _serialize_updated(updated, admin, repos)


@router.post("/{booking_id}/remind")
async def remind_booking(
    booking_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    if not ObjectId.is_valid(booking_id):
        raise HTTPException(404, "Booking not found")
    oid = ObjectId(booking_id)
    now = datetime.now(timezone.utc)

    try:
        updated = await repos.booking_service.mark_reminded(admin.tenant_id, oid, now)
    except BookingNotFound:
        raise HTTPException(404, "Booking not found")
    except CancelledNotRemindable:
        raise HTTPException(409, "Cancelled bookings cannot be reminded")
    except RemindTooSoon:
        raise HTTPException(429, "A reminder was sent recently. Try again in a minute.")

    schedule_booking_email(repos, admin.tenant_id, updated, "reminder")
    return {"sent": True, "last_reminded_at": now.isoformat()}


@router.post("/{booking_id}/confirm")
async def confirm_booking(
    booking_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    if not ObjectId.is_valid(booking_id):
        raise HTTPException(404, "Booking not found")
    oid = ObjectId(booking_id)

    try:
        updated = await repos.booking_service.confirm_booking(
            admin.tenant_id, oid, admin.user_id
        )
    except BookingNotFound:
        raise HTTPException(404, "Booking not found")
    except AlreadyConfirmed:
        raise HTTPException(409, "Booking already confirmed")
    except CancelledNotConfirmable:
        raise HTTPException(409, "Cancelled bookings cannot be confirmed")

    return await _serialize_updated(updated, admin, repos)


async def _serialize_updated(updated: dict, admin: AdminContext, repos: Repositories) -> dict:
    tz_name = await _tenant_tz_name(admin, repos)
    service = await repos.scoped("services", admin.tenant_id, kind="service").get(
        updated["service_id"]
    )
    provider = None
    if updated.get("provider_id"):
        provider = await repos.scoped("services", admin.tenant_id, kind="provider").get(
            updated["provider_id"]
        )
    return _serialize(updated, service, provider, ZoneInfo(tz_name))
