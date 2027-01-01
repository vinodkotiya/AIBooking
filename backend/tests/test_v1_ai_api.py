"""AI booking API (/api/v1): tool flow, tenant identification and the OpenAPI file."""
from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest
from bson import ObjectId

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.email.sender import set_email_sender
from app.ratelimit import default_limiter
from tests.conftest import make_client, make_repos
from tests.fakes.fake_email import FakeEmailSender
from tests.seed import seed_provider, seed_service_v2, seed_tenant

SLUG = "acme"
DATE = "2035-06-12"
TOOLS = {
    "list_services",
    "list_providers",
    "get_availability",
    "create_booking",
    "get_booking",
    "cancel_booking",
    "reschedule_booking",
}


@pytest.fixture
def env():
    default_limiter.reset()
    set_email_sender(FakeEmailSender())
    repos = make_repos()
    weekly = [{"weekday": d, "start": "09:00:00", "end": "17:00:00"} for d in range(7)]

    async def seed():
        tid = await seed_tenant(repos, SLUG, name="Acme")
        pid = await seed_provider(repos, tid, name="Pat", weekly_hours=weekly, buffer_minutes=15)
        sid = await seed_service_v2(
            repos, tid, pid, name="Cut", description="d", session_type="in_person",
            meeting_link=None, location="Room 1",
            duration_prices=[{"duration_minutes": 30, "price": Decimal("20")}],
        )
        return tid, pid, sid

    tid, pid, sid = asyncio.run(seed())
    client = make_client(repos)
    client.app.dependency_overrides[get_current_admin] = lambda: AdminContext(tid, ObjectId(), "admin")
    yield client, repos, str(sid), str(pid), tid
    set_email_sender(None)


def test_full_booking_flow_by_tenant_slug(env):
    c, _, sid, pid, _ = env
    q = {"tenant_slug": SLUG}

    r = c.get("/api/v1/services", params=q)
    assert r.status_code == 200
    svc = r.json()["services"][0]
    assert svc["service_id"] == sid and svc["provider_id"] == pid
    assert svc["durations"] == [{"duration_minutes": 30, "price": "20.00"}]

    r = c.get("/api/v1/providers", params=q)
    assert r.json()["providers"][0]["service_ids"] == [sid]

    r = c.get("/api/v1/availability", params={**q, "service_id": sid, "duration_minutes": 30})
    assert r.json()["available_dates"] and r.json()["slots"] == []

    r = c.get("/api/v1/availability", params={**q, "service_id": sid, "duration_minutes": 30, "date": DATE})
    slots = r.json()["slots"]
    assert slots and r.json()["date"] == DATE

    body = {
        "service_id": sid, "duration_minutes": 30, "start_datetime": slots[0],
        "customer_name": "Sam", "customer_email": "sam@example.com", "customer_phone": "555",
    }
    r = c.post("/api/v1/bookings", params=q, json=body)
    assert r.status_code == 201, r.text
    b = r.json()
    token = b["manage_token"]
    assert b["status"] == "confirmed" and token and b["message"].startswith("Booked:")

    # The same slot is now taken.
    assert c.post("/api/v1/bookings", params=q, json=body).status_code == 409

    r = c.get(f"/api/v1/bookings/{token}")
    assert r.status_code == 200 and r.json()["can_cancel"] is True

    r = c.get("/api/v1/availability", params={"manage_token": token, "date": "2035-06-13"})
    assert r.status_code == 200
    new = r.json()["slots"][0]
    r = c.post(f"/api/v1/bookings/{token}/reschedule", json={"start_datetime": new})
    assert r.status_code == 200 and r.json()["start_datetime"].startswith("2035-06-13")

    r = c.post(f"/api/v1/bookings/{token}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert c.post(f"/api/v1/bookings/{token}/cancel").status_code == 409


def test_tenant_identification_errors(env):
    c, *_ = env
    assert c.get("/api/v1/services").status_code == 400
    assert c.get("/api/v1/services", params={"tenant_slug": "nope"}).status_code == 404
    assert c.get("/api/v1/services", headers={"X-API-Key": "okb_" + "A" * 43}).status_code == 401
    assert c.get("/api/v1/bookings/" + "x" * 43).status_code == 404


def test_api_key_identifies_tenant(env):
    c, repos, *_ = env
    assert c.get("/api/admin/api-key").json()["has_key"] is False
    created = c.post("/api/admin/api-key")
    assert created.status_code == 201
    key = created.json()["api_key"]
    assert key.startswith("okb_")
    assert "api_key" not in c.get("/api/admin/api-key").json()

    h = {"X-API-Key": key}
    assert c.get("/api/v1/services", headers=h).status_code == 200
    assert c.get("/api/v1/services", headers=h, params={"tenant_slug": "other"}).status_code == 400

    rotated = c.post("/api/admin/api-key").json()["api_key"]
    assert c.get("/api/v1/services", headers=h).status_code == 401
    assert c.get("/api/v1/services", headers={"X-API-Key": rotated}).status_code == 200

    assert c.delete("/api/admin/api-key").status_code == 204
    assert c.get("/api/v1/services", headers={"X-API-Key": rotated}).status_code == 401


def test_openapi_file_describes_only_the_tools(env):
    c, *_ = env
    r = c.get("/api/v1/openapi.json")
    assert r.status_code == 200
    spec = r.json()
    assert spec["openapi"].startswith("3.1")
    ops = {
        op["operationId"]
        for item in spec["paths"].values()
        for op in item.values()
        if isinstance(op, dict)
    }
    assert ops == TOOLS
    assert all(p.startswith("/api/v1/") for p in spec["paths"])
    assert "ApiKeyAuth" in spec["components"]["securitySchemes"]
    for item in spec["paths"].values():
        for op in item.values():
            assert op["summary"] and op["description"]
    assert spec["servers"][0]["url"].startswith("http")
