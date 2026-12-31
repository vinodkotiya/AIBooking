"""Prepay booking returns pending + payment_url and shows as pending in admin.

Feature: public-500-hideprice, regression for Requirements 2.5, 3.5
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.ratelimit import default_limiter
from app.routers import admin_bookings, public
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service_v2, seed_tenant

LINK = "https://pay.example.com/checkout/abc"


def test_prepay_booking_is_pending_with_payment_url_and_listed_pending():
    default_limiter.reset()
    repos = make_repos()

    async def seed():
        tid = await seed_tenant(repos, "acme", tz="UTC", name="T")
        pid = await seed_provider(
            repos, tid, name="Pat", buffer_minutes=0,
            weekly_hours=[{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)],
        )
        sid = await seed_service_v2(
            repos, tid, pid, name="Svc", description="d",
            duration_prices=[{"duration_minutes": 30, "price": Decimal("25")}],
            booking_type="prepay", session_type="in_person",
            meeting_link=None, location="Room 1", payment_url=LINK,
        )
        return tid, pid, sid

    tid, pid, sid = asyncio.run(seed())

    app = FastAPI()
    app.include_router(public.router)
    app.include_router(admin_bookings.router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tid, ObjectId(), "admin")
    client = TestClient(app)

    start = datetime(2035, 1, 3, 10, 0, tzinfo=ZoneInfo("UTC"))
    resp = client.post(
        "/api/public/tenants/acme/bookings",
        json={
            "provider_id": str(pid),
            "service_id": str(sid),
            "start_datetime": start.isoformat(),
            "duration": 30,
            "customer_name": "Jane Doe",
            "customer_email": "jane@example.com",
            "customer_phone": "+1555000111",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["status"] == "pending"
    assert data["payment_url"] == LINK

    rows = client.get("/api/admin/bookings").json()["bookings"]
    assert [r["id"] for r in rows] == [data["id"]]
    assert rows[0]["status"] == "pending"
    pending = client.get("/api/admin/bookings?status=pending").json()["bookings"]
    assert [r["id"] for r in pending] == [data["id"]]
