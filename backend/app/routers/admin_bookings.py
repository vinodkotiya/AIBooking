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
from app.repo.booking_service import AlreadyCancelled, BookingNotFound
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


def _serialize(doc: dict, service_name: str | None, tz: ZoneInfo) -> dict:
    return {
        "id": str(doc["_id"]),
        "service_id": str(doc["service_id"]),
        "service_name": service_name,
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
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    tz_name = await _tenant_tz_name(admin, repos)
    tz = ZoneInfo(tz_name)

    repo = repos.scoped("bookings", admin.tenant_id)
    where = [Cond("status", "=", status)] if status else []
    docs = await repo.list(where, order_by=("start_datetime", "DESC"))

    service_repo = repos.scoped("services", admin.tenant_id, kind="service")
    ids = list({d["service_id"] for d in docs})
    names: dict[ObjectId, str] = {}
    if ids:
        for s in await service_repo.list([Cond("_id", "IN", ids)]):
            names[s["_id"]] = s.get("name")

    return {
        "timezone": tz_name,
        "bookings": [_serialize(d, names.get(d["service_id"]), tz) for d in docs],
    }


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

    tz_name = await _tenant_tz_name(admin, repos)
    service = await repos.scoped("services", admin.tenant_id, kind="service").get(
        updated["service_id"]
    )
    return _serialize(updated, service.get("name") if service else None, ZoneInfo(tz_name))
