"""Property test for admin tenant isolation across services, providers and tenant routes."""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_providers import router as providers_router
from app.routers.admin_services import router as services_router
from app.routers.admin_tenant import router as tenant_router
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_tenant

ZONES = ["UTC", "Europe/Paris", "America/New_York", "Asia/Tokyo", "Australia/Sydney"]
names = st.text(alphabet="abcdefghij XYZ", min_size=1, max_size=12).filter(lambda s: s.strip())


def _service_body(name: str, tenant_id: ObjectId | None = None, provider_id: ObjectId | None = None) -> dict:
    body = {
        "name": name,
        "description": "d",
        "duration_prices": [{"duration_minutes": 30, "price": "0"}],
        "booking_type": "free",
        "session_type": "in_person",
        "location": "Somewhere",
    }
    if tenant_id is not None:
        body["tenant_id"] = str(tenant_id)
    if provider_id is not None:
        body["provider_id"] = str(provider_id)
    return body


def _raw(repos, collection: str, tenant_id: ObjectId) -> list[dict]:
    return asyncio.run(repos.scoped(collection, tenant_id).list())


def _tenant(repos, tenant_id: ObjectId) -> dict:
    tid = str(tenant_id)
    return asyncio.run(repos.tenants.read_item(tid, tid))


def _build(n_a: int, n_b: int, tz_a: str, tz_b: str):
    repos = make_repos()

    async def seed():
        a = await seed_tenant(repos, "a", tz_a)
        b = await seed_tenant(repos, "b", tz_b)
        return a, b

    tenant_a, tenant_b = asyncio.run(seed())
    app = FastAPI()
    for r in (services_router, providers_router, tenant_router):
        app.include_router(r)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tenant_a, ObjectId(), "admin")
    client = TestClient(app)

    # Seed tenant-B data directly, and tenant-A data through the API.
    async def seed_b():
        ids = {"providers": [], "services": []}
        for i in range(n_b):
            p = await seed_provider(repos, tenant_b, name=f"bp{i}", image_url=None, schema_version=2, active=True)
            s = await repos.scoped("services", tenant_b, "service").insert(
                {**_service_body(f"bs{i}", provider_id=p), "provider_id": p, "active": True, "schema_version": 2}
            )
            ids["providers"].append(p)
            ids["services"].append(s)
        return ids
    b_ids = asyncio.run(seed_b())
    a_ids = {"providers": [], "services": []}
    for i in range(n_a):
        a_ids["providers"].append(client.post("/api/admin/providers", json={"name": f"ap{i}"}).json()["id"])
        a_ids["services"].append(
            client.post("/api/admin/services", json=_service_body(f"as{i}", provider_id=a_ids["providers"][-1])).json()["id"]
        )
    return client, repos, tenant_a, tenant_b, a_ids, b_ids


# Feature: multi-tenant-booking-mvp, Property 15: Admin operations are tenant-isolated
@settings(max_examples=100, deadline=None)
@given(
    n_a=st.integers(0, 3),
    n_b=st.integers(1, 3),
    tz_a=st.sampled_from(ZONES),
    tz_b=st.sampled_from(ZONES),
    new_tz=st.sampled_from(ZONES),
    name=names,
    pick=st.integers(0, 2),
)
def test_admin_operations_are_tenant_isolated(n_a, n_b, tz_a, tz_b, new_tz, name, pick):
    """**Validates: Requirements 9.1, 9.2, 9.3, 9.4, 9.5, 10.1, 11.1, 11.2**"""
    client, repos, tenant_a, tenant_b, a_ids, b_ids = _build(n_a, n_b, tz_a, tz_b)
    b_services_before = _raw(repos, "services", tenant_b)
    b_tenant_before = _tenant(repos, tenant_b)
    b_sid = str(b_ids["services"][pick % n_b])
    b_pid = str(b_ids["providers"][pick % n_b])

    # List: only A's documents.
    listed_s = client.get(f"/api/admin/services?tenant_id={tenant_b}").json()
    listed_p = client.get(f"/api/admin/providers?tenant_id={tenant_b}").json()
    assert sorted(s["id"] for s in listed_s) == sorted(a_ids["services"])
    assert sorted(p["id"] for p in listed_p) == sorted(a_ids["providers"])

    # Read / update / deactivate / delete B's documents -> 404, B unchanged.
    assert client.get(f"/api/admin/services/{b_sid}").status_code == 404
    if a_ids["providers"]:
        assert client.put(f"/api/admin/services/{b_sid}", json=_service_body(name, tenant_a, a_ids["providers"][0])).status_code == 404
    assert client.post(f"/api/admin/services/{b_sid}/deactivate").status_code == 404
    assert client.put(f"/api/admin/providers/{b_pid}", json={"name": name}).status_code == 404
    assert client.delete(f"/api/admin/providers/{b_pid}").status_code in (404, 405)

    # Create with B's tenant_id in body and query -> stored under A.
    a_pid = client.post("/api/admin/providers", json={"name": "extra"}).json()["id"]
    created_s = client.post(f"/api/admin/services?tenant_id={tenant_b}", json=_service_body(name, tenant_b, a_pid))
    created_p = client.post(f"/api/admin/providers?tenant_id={tenant_b}", json={"name": name, "tenant_id": str(tenant_b)})
    assert created_s.status_code == 201 and created_p.status_code == 201
    for coll_id in (created_s.json()["id"], created_p.json()["id"]):
        doc = asyncio.run(repos.scoped("services", tenant_a).get(ObjectId(coll_id)))
        assert doc["tenant_id"] == tenant_a

    # Update A's own document with B's tenant_id in body: it stays with A.
    if a_ids["services"]:
        r = client.put(f"/api/admin/services/{a_ids['services'][0]}", json=_service_body(name, tenant_b, a_pid))
        assert r.status_code == 200
        doc = asyncio.run(repos.scoped("services", tenant_a).get(ObjectId(a_ids["services"][0])))
        assert doc["tenant_id"] == tenant_a

    # A service cannot reference B's provider.
    r = client.post("/api/admin/services", json=_service_body(name, provider_id=ObjectId(b_pid)))
    assert r.status_code == 404

    # Tenant route: only A's tenant is read or written.
    got = client.get(f"/api/admin/tenant?tenant_id={tenant_b}").json()
    assert got["id"] == str(tenant_a) and got["timezone"] == tz_a
    put = client.put(f"/api/admin/tenant?tenant_id={tenant_b}", json={"timezone": new_tz, "tenant_id": str(tenant_b)})
    assert put.status_code == 200 and put.json()["id"] == str(tenant_a)

    # Tenant B data unchanged throughout.
    assert _raw(repos, "services", tenant_b) == b_services_before
    assert _tenant(repos, tenant_b) == b_tenant_before
    assert _tenant(repos, tenant_a)["timezone"] == new_tz
