"""Admin bookings list: provider filter, bulk name resolution, snapshot fields.

**Validates: Requirements 13.2, 13.3, 13.4, 13.5**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_bookings import router
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_provider, seed_service, seed_tenant

TENANT = ObjectId()
START = datetime(2030, 1, 7, 9, 0, tzinfo=timezone.utc)


def _client(repos):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


def test_list_snapshot_filter_and_missing_names():
    repos = make_repos()

    async def seed():
        await seed_tenant(repos, "t", "UTC", tenant_id=TENANT, name="T")
        p1 = await seed_provider(repos, TENANT, name="Ann", active=False)
        p2 = await seed_provider(repos, TENANT, name="Bob")
        s1 = await seed_service(repos, TENANT, name="Cut", provider_id=p1, active=False,
                                booking_type="prepay")
        gone_provider, gone_service = ObjectId(), ObjectId()
        snap = dict(duration_minutes=30, price=Decimal("25.50"), currency="CAD")
        b1 = await seed_booking(repos, TENANT, s1, p1, START, START + timedelta(minutes=30),
                                provider_id=p1, **snap)
        b2 = await seed_booking(repos, TENANT, gone_service, gone_provider,
                                START + timedelta(hours=1), START + timedelta(hours=2),
                                provider_id=gone_provider, **snap)
        await seed_booking(repos, TENANT, s1, p1, START + timedelta(days=1),
                           START + timedelta(days=1, hours=1), schema_version=1)
        return p1, p2, s1, b1, b2, gone_provider

    p1, p2, s1, b1, b2, gone = asyncio.run(seed())
    client = _client(repos)

    rows = client.get("/api/admin/bookings").json()["bookings"]
    assert len(rows) == 2
    by_id = {r["id"]: r for r in rows}
    r1 = by_id[str(b1)]
    assert r1["provider_id"] == str(p1) and r1["provider_name"] == "Ann"
    assert r1["service_name"] == "Cut" and r1["booking_type"] == "prepay"
    assert r1["duration_minutes"] == 30 and r1["price"] == "25.50" and r1["currency"] == "CAD"
    r2 = by_id[str(b2)]
    assert r2["provider_name"] is None and r2["service_name"] is None and r2["booking_type"] is None

    only = client.get(f"/api/admin/bookings?provider_id={p1}").json()["bookings"]
    assert [r["id"] for r in only] == [str(b1)]
    assert client.get(f"/api/admin/bookings?provider_id={p2}").json()["bookings"] == []


def test_cancel_returns_snapshot():
    repos = make_repos()

    async def seed():
        await seed_tenant(repos, "t", "UTC", tenant_id=TENANT, name="T")
        p = await seed_provider(repos, TENANT, name="Ann")
        s = await seed_service(repos, TENANT, provider_id=p)
        return p, await seed_booking(repos, TENANT, s, p, START, START + timedelta(minutes=30),
                                     provider_id=p, duration_minutes=30, price=Decimal("5"),
                                     currency="CAD")

    p, b = asyncio.run(seed())
    resp = _client(repos).post(f"/api/admin/bookings/{b}/cancel")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "cancelled" and body["provider_name"] == "Ann"
