"""Property 5: Tenant isolation across the admin routers.

Feature: provider-services-pricing, Property 5: Tenant isolation
**Validates: Requirements 2.5, 2.6, 5.3, 5.11, 13.4, 14.4**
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
from app.routers.admin_availability import router as availability_router
from app.routers.admin_bookings import router as bookings_router
from app.routers.admin_providers import router as providers_router
from app.routers.admin_services import router as services_router
from tests.conftest import make_repos
from tests.seed import seed_availability, seed_booking, seed_provider, seed_tenant

BASE = datetime(2030, 1, 1, 9, 0, tzinfo=timezone.utc)
names = st.text(alphabet="abcdefghij XYZ", min_size=1, max_size=12).filter(lambda s: s.strip())


def _service_body(pid, name="Consult"):
    return {
        "provider_id": str(pid),
        "name": name,
        "booking_type": "free",
        "session_type": "online",
        "meeting_link": "https://meet.example/x",
        "duration_prices": [{"duration_minutes": 30, "price": "10.00"}],
    }


def _sid(doc):
    return doc.get("id") or doc.get("_id")


def _snapshot(repos, tenant_id):
    async def go():
        out = {}
        out["providers"] = await repos.scoped("services", tenant_id, "provider").list()
        out["services"] = await repos.scoped("services", tenant_id, "service").list()
        out["availability"] = await repos.scoped("availability", tenant_id).list()
        out["bookings"] = await repos.scoped("bookings", tenant_id).list()
        return {k: sorted(v, key=lambda d: str(d["_id"])) for k, v in out.items()}

    return asyncio.run(go())


async def _seed_tenant_data(repos, tenant, n_prov, n_svc, n_av, n_bk):
    provs, svcs, avs, bks = [], [], [], []
    for i in range(n_prov):
        pid = await seed_provider(repos, tenant, name=f"p{i}", schema_version=2, active=True)
        provs.append(pid)
        for j in range(n_svc):
            sid = await repos.scoped("services", tenant, "service").insert(
                {**_service_body(pid, f"s{i}{j}"), "provider_id": pid, "active": True, "schema_version": 2}
            )
            svcs.append(sid)
            for k in range(n_bk):
                start = BASE + timedelta(hours=k)
                bks.append(
                    await seed_booking(
                        repos, tenant, sid, pid, start, start + timedelta(minutes=30),
                        provider_id=pid, schema_version=2,
                    )
                )
        for k in range(n_av):
            avs.append(
                await seed_availability(
                    repos, tenant, provider_id=pid, date="2030-01-02", start_time="10:00",
                    end_time="11:00", type="blocked", schema_version=2,
                )
            )
    return provs, svcs, avs, bks


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    a=st.tuples(st.integers(0, 2), st.integers(0, 2), st.integers(0, 2), st.integers(0, 2)),
    b=st.tuples(st.integers(1, 2), st.integers(1, 2), st.integers(1, 2), st.integers(1, 2)),
    name=names,
    pick=st.integers(0, 10),
)
def test_property_5_tenant_isolation(a, b, name, pick):
    """Feature: provider-services-pricing, Property 5: Tenant isolation"""
    repos = make_repos()

    async def seed():
        ta = await seed_tenant(repos, "a")
        tb = await seed_tenant(repos, "b")
        da = await _seed_tenant_data(repos, ta, *a)
        db = await _seed_tenant_data(repos, tb, *b)
        return ta, tb, da, db

    ta, tb, (a_p, a_s, a_av, a_bk), (b_p, b_s, b_av, b_bk) = asyncio.run(seed())

    app = FastAPI()
    for r in (providers_router, services_router, availability_router, bookings_router):
        app.include_router(r)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(ta, ObjectId(), "admin")
    client = TestClient(app)

    before_b = _snapshot(repos, tb)
    before_a_providers = _snapshot(repos, ta)["providers"]

    # Lists return only A's documents.
    assert sorted(_sid(p) for p in client.get("/api/admin/providers").json()) == sorted(map(str, a_p))
    assert sorted(_sid(s) for s in client.get("/api/admin/services").json()) == sorted(map(str, a_s))
    assert sorted(_sid(e) for e in client.get("/api/admin/availability").json()) == sorted(map(str, a_av))
    listed = client.get("/api/admin/bookings").json()["bookings"]
    assert sorted(x["id"] for x in listed) == sorted(map(str, a_bk))
    # Filtering by B's provider id yields nothing from B.
    assert client.get(f"/api/admin/bookings?provider_id={b_p[0]}").json()["bookings"] == []
    assert client.get(f"/api/admin/availability?provider_id={b_p[0]}").json() == []

    b_pid = b_p[pick % len(b_p)]
    b_sid = b_s[pick % len(b_s)]
    b_eid = b_av[pick % len(b_av)]

    # Get / update / deactivate / activate / delete of B ids from A -> 404.
    assert client.get(f"/api/admin/providers/{b_pid}").status_code == 404
    assert client.put(f"/api/admin/providers/{b_pid}", json={"name": name}).status_code == 404
    assert client.post(f"/api/admin/providers/{b_pid}/deactivate").status_code == 404
    assert client.post(f"/api/admin/providers/{b_pid}/activate").status_code == 404
    assert client.delete(f"/api/admin/providers/{b_pid}").status_code in (404, 405)

    assert client.get(f"/api/admin/services/{b_sid}").status_code == 404
    if a_p:
        assert client.put(f"/api/admin/services/{b_sid}", json=_service_body(a_p[0], name)).status_code == 404
    assert client.post(f"/api/admin/services/{b_sid}/deactivate").status_code == 404
    assert client.post(f"/api/admin/services/{b_sid}/activate").status_code == 404
    assert client.delete(f"/api/admin/services/{b_sid}").status_code in (404, 405)

    assert client.delete(f"/api/admin/availability/{b_eid}").status_code == 404
    assert client.post(f"/api/admin/bookings/{b_bk[0]}/cancel").status_code == 404

    # Create service for A with B's provider id -> 404; availability likewise.
    assert client.post("/api/admin/services", json=_service_body(b_pid, name)).status_code == 404
    assert (
        client.post(
            "/api/admin/availability",
            json={"provider_id": str(b_pid), "date": "2030-01-03", "start_time": "10:00",
                  "end_time": "11:00", "type": "blocked"},
        ).status_code
        == 404
    )

    # B is untouched; A's providers are untouched too.
    assert _snapshot(repos, tb) == before_b
    assert _snapshot(repos, ta)["providers"] == before_a_providers
