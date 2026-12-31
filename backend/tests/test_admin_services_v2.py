"""Admin services router (provider-owned services, duration prices).

Feature: provider-services-pricing, Property 17: deactivation preserves bookings
**Validates: Requirements 5.1, 5.2, 5.3, 5.11, 6.2, 6.3, 6.6**
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_services import router
from app.tenancy.repository import Cond
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_provider

TENANT_A = ObjectId()
TENANT_B = ObjectId()
BASE = datetime(2030, 1, 1, 9, 0, tzinfo=timezone.utc)


def _setup():
    repos = make_repos()
    pa = asyncio.run(seed_provider(repos, TENANT_A, schema_version=2))
    pb = asyncio.run(seed_provider(repos, TENANT_B, schema_version=2))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT_A, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app), repos, pa, pb


def _body(pid, **kw):
    b = {
        "provider_id": str(pid),
        "name": "Consult",
        "booking_type": "free",
        "session_type": "online",
        "meeting_link": "https://meet.example/x",
        "duration_prices": [{"duration_minutes": 30, "price": "25.00"}],
    }
    b.update(kw)
    return b


def test_crud_activate_deactivate_and_filter():
    client, _, pa, _ = _setup()
    r = client.post("/api/admin/services", json=_body(pa))
    assert r.status_code == 201, r.text
    sid = r.json()["id"] if "id" in r.json() else r.json()["_id"]
    assert r.json()["schema_version"] == 2 and r.json()["active"] is True

    assert client.get(f"/api/admin/services/{sid}").status_code == 200
    assert len(client.get(f"/api/admin/services?provider_id={pa}").json()) == 1
    assert client.get(f"/api/admin/services?provider_id={ObjectId()}").status_code == 404

    u = client.put(
        f"/api/admin/services/{sid}",
        json=_body(pa, name="Renamed", duration_prices=[{"duration_minutes": 60, "price": "0"}]),
    )
    assert u.status_code == 200 and u.json()["name"] == "Renamed"

    assert client.post(f"/api/admin/services/{sid}/deactivate").json()["active"] is False
    assert client.post(f"/api/admin/services/{sid}/activate").json()["active"] is True


def test_provider_of_other_tenant_or_missing_is_404():
    client, _, _, pb = _setup()
    assert client.post("/api/admin/services", json=_body(pb)).status_code == 404
    assert client.post("/api/admin/services", json=_body(ObjectId())).status_code == 404


def test_cross_tenant_service_is_404_and_unchanged():
    client, repos, pa, pb = _setup()
    from tests.seed import seed_service  # noqa: F401

    foreign = asyncio.run(
        repos.scoped("services", TENANT_B, "service").insert(
            {**_body(pb), "provider_id": pb, "active": True,
             "duration_prices": [{"duration_minutes": 30, "price": "1"}]}
        )
    )
    assert client.get(f"/api/admin/services/{foreign}").status_code == 404
    assert client.put(f"/api/admin/services/{foreign}", json=_body(pa)).status_code == 404
    assert client.post(f"/api/admin/services/{foreign}/deactivate").status_code == 404
    assert asyncio.run(repos.scoped("services", TENANT_B, "service").get(foreign))["active"] is True


def test_legacy_service_is_skipped_and_404():
    client, repos, pa, _ = _setup()
    legacy = asyncio.run(
        repos.scoped("services", TENANT_A, "service").insert(
            {"name": "old", "durations": [30], "price": "5", "schema_version": 1}
        )
    )
    assert client.get("/api/admin/services").json() == []
    assert client.get(f"/api/admin/services/{legacy}").status_code == 404


booking_st = st.fixed_dictionaries(
    {
        "status": st.sampled_from(["confirmed", "pending", "cancelled"]),
        "offset_min": st.integers(min_value=0, max_value=60 * 24 * 30),
    }
)


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(bookings=st.lists(booking_st, max_size=6))
def test_property_17_deactivation_never_blocked_and_bookings_unchanged(bookings):
    """Feature: provider-services-pricing, Property 17: Deactivation preserves bookings"""
    client, repos, pa, _ = _setup()
    sid = client.post("/api/admin/services", json=_body(pa)).json()["id"]

    async def seed():
        for b in bookings:
            start = BASE + timedelta(minutes=b["offset_min"])
            await seed_booking(
                repos, TENANT_A, ObjectId(sid), pa, start, start + timedelta(minutes=30),
                status=b["status"], provider_id=pa, schema_version=2,
            )

    asyncio.run(seed())

    async def snap():
        return sorted(await repos.scoped("bookings", TENANT_A).list([Cond("service_id", "=", ObjectId(sid))]),
                      key=lambda d: d["_id"])

    before = asyncio.run(snap())
    r = client.post(f"/api/admin/services/{sid}/deactivate")
    assert r.status_code == 200 and r.json()["active"] is False
    assert asyncio.run(snap()) == before
    assert client.get(f"/api/admin/services/{sid}").status_code == 200
