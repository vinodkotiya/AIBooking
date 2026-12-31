"""POST /api/admin/bookings/{id}/confirm route behavior."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_bookings import router
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_provider, seed_service, seed_tenant

TENANT = ObjectId()
ADMIN = ObjectId()
START = datetime(2030, 1, 7, 9, 0, tzinfo=timezone.utc)


def _client(repos):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT, ADMIN, "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


def _setup(status: str):
    repos = make_repos()

    async def seed():
        await seed_tenant(repos, "t", "UTC", tenant_id=TENANT, name="T")
        p = await seed_provider(repos, TENANT, name="Ann")
        s = await seed_service(repos, TENANT, provider_id=p)
        return await seed_booking(repos, TENANT, s, p, START, START + timedelta(minutes=30),
                                  provider_id=p, status=status)

    return repos, asyncio.run(seed())


def test_confirm_pending_returns_confirmed_row():
    repos, b = _setup("pending")
    resp = _client(repos).post(f"/api/admin/bookings/{b}/confirm")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == str(b) and body["status"] == "confirmed"
    assert body["provider_name"] == "Ann"
    stored = asyncio.run(repos.scoped("bookings", TENANT).get(b))
    assert stored["confirmed_by"] == ADMIN and stored["confirmed_at"] is not None


def test_confirm_already_confirmed_is_409():
    repos, b = _setup("confirmed")
    resp = _client(repos).post(f"/api/admin/bookings/{b}/confirm")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Booking already confirmed"


def test_confirm_cancelled_is_409():
    repos, b = _setup("cancelled")
    resp = _client(repos).post(f"/api/admin/bookings/{b}/confirm")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Cancelled bookings cannot be confirmed"


def test_confirm_unknown_and_invalid_id_are_404():
    repos, _ = _setup("pending")
    client = _client(repos)
    for bad in (str(ObjectId()), "not-an-id"):
        resp = client.post(f"/api/admin/bookings/{bad}/confirm")
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Booking not found"
