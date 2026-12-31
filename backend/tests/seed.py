"""Async seeding helpers for tests, built on the real repository layer.

All helpers take a ``Repositories`` (see ``tests.conftest.make_repos``) and domain
dicts (ObjectId, tz-aware datetime, Decimal); the codec converts them to items.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from bson import ObjectId

from app.db import Repositories
from app.tenancy.provisioning import create_tenant, create_user


async def seed_tenant(
    repos: Repositories,
    slug: str,
    tz: str = "UTC",
    tenant_id: ObjectId | None = None,
    name: str | None = None,
) -> ObjectId:
    tenant = {"name": name or slug, "tenant_slug": slug, "timezone": tz}
    if tenant_id is not None:
        tenant["_id"] = tenant_id
    return await create_tenant(repos, tenant)


async def seed_user(
    repos: Repositories,
    tenant_id: ObjectId,
    email: str,
    oid: str | None = None,
) -> ObjectId:
    return await create_user(
        repos, {"tenant_id": tenant_id, "email": email, "oid": oid, "role": "admin"}
    )


async def seed_service(repos: Repositories, tenant_id: ObjectId, **fields) -> ObjectId:
    doc = {
        "name": "Consult",
        "description": "",
        "durations": [30],
        "buffer_minutes": 0,
        "price": Decimal("0"),
        "booking_type": "free",
        "session_type": "online",
        "meeting_link": "https://meet.example/x",
        "active": True,
        "weekly_hours": [],
        **fields,
    }
    return await repos.scoped("services", tenant_id, "service").insert(doc)


async def seed_provider(repos: Repositories, tenant_id: ObjectId, **fields) -> ObjectId:
    doc = {"name": "Provider", "weekly_hours": [], "active": True, **fields}
    return await repos.scoped("services", tenant_id, "provider").insert(doc)


async def seed_booking(
    repos: Repositories,
    tenant_id: ObjectId,
    service_id: ObjectId,
    resource_id: ObjectId,
    start: datetime,
    end: datetime,
    **fields,
) -> ObjectId:
    """Insert a booking document directly (no claim documents)."""
    doc = {
        "service_id": service_id,
        "resource_id": resource_id,
        "customer_name": "Test",
        "customer_email": "test@example.com",
        "customer_phone": "123",
        "start_datetime": start,
        "end_datetime": end,
        "buffer_end_datetime": end,
        "status": "confirmed",
        "created_at": datetime.now(timezone.utc),
        **fields,
    }
    return await repos.scoped("bookings", tenant_id).insert(doc)


async def seed_availability(repos: Repositories, tenant_id: ObjectId, **fields) -> ObjectId:
    """``fields`` needs date, start_time, end_time, type and service_id or provider_id."""
    return await repos.scoped("availability", tenant_id).insert(dict(fields))


async def seed_service_v2(
    repos: Repositories, tenant_id: ObjectId, provider_id: ObjectId, **fields
) -> ObjectId:
    """Insert a schema-v2 service (provider-owned, with duration_prices)."""
    doc = {
        "provider_id": provider_id,
        "name": "Consult",
        "description": "",
        "booking_type": "free",
        "session_type": "online",
        "meeting_link": "https://meet.example/x",
        "duration_prices": [
            {"duration_minutes": d, "price": Decimal("0")} for d in (15, 30, 45, 60)
        ],
        "active": True,
        **fields,
    }
    return await repos.scoped("services", tenant_id, "service").insert(doc)
