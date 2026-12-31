"""Admin providers router: CRUD, activate/deactivate, service_count, isolation, legacy skip."""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_providers import router
from tests.conftest import make_repos
from tests.seed import seed_provider

TA = ObjectId()
TB = ObjectId()


def _client(repos, tenant=TA):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tenant, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


def _seed_service(repos, tenant, provider_id, **extra):
    doc = {"name": "S", "provider_id": provider_id, "active": True, **extra}
    return asyncio.run(repos.scoped("services", tenant, "service").insert(doc))


def test_create_get_update_roundtrip():
    repos = make_repos()
    c = _client(repos)
    r = c.post("/api/admin/providers", json={"name": "Ann", "buffer_minutes": 10})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["active"] is True and body["buffer_minutes"] == 10 and body["service_count"] == 0
    pid = body["id"]

    wh = [{"weekday": 1, "start": "09:00", "end": "12:00"}]
    r = c.put(f"/api/admin/providers/{pid}", json={"name": "Ann B", "buffer_minutes": 5, "weekly_hours": wh})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Ann B" and r.json()["buffer_minutes"] == 5
    assert len(r.json()["weekly_hours"]) == 1

    g = c.get(f"/api/admin/providers/{pid}")
    assert g.status_code == 200 and g.json()["weekly_hours"][0]["weekday"] == 1


def test_validation_422():
    c = _client(make_repos())
    assert c.post("/api/admin/providers", json={"name": "  "}).status_code == 422
    assert c.post("/api/admin/providers", json={"name": "x", "buffer_minutes": -1}).status_code == 422
    overlap = [
        {"weekday": 1, "start": "09:00", "end": "12:00"},
        {"weekday": 1, "start": "11:00", "end": "13:00"},
    ]
    assert c.post("/api/admin/providers", json={"name": "x", "weekly_hours": overlap}).status_code == 422


def test_deactivate_activate_and_no_delete():
    repos = make_repos()
    c = _client(repos)
    pid = c.post("/api/admin/providers", json={"name": "Ann"}).json()["id"]
    r = c.post(f"/api/admin/providers/{pid}/deactivate")
    assert r.status_code == 200 and r.json()["active"] is False
    assert c.get(f"/api/admin/providers/{pid}").json()["active"] is False
    r = c.post(f"/api/admin/providers/{pid}/activate")
    assert r.json()["active"] is True
    assert c.delete(f"/api/admin/providers/{pid}").status_code == 405


def test_list_service_count():
    repos = make_repos()
    c = _client(repos)
    pid = c.post("/api/admin/providers", json={"name": "Ann"}).json()["id"]
    c.post("/api/admin/providers", json={"name": "Bob"})
    _seed_service(repos, TA, ObjectId(pid))
    _seed_service(repos, TA, ObjectId(pid), active=False)
    rows = {r["name"]: r for r in c.get("/api/admin/providers").json()}
    assert rows["Ann"]["service_count"] == 2
    assert rows["Bob"]["service_count"] == 0


def test_tenant_isolation_404():
    repos = make_repos()
    b_pid = asyncio.run(seed_provider(repos, TB, schema_version=2, active=True))
    c = _client(repos, TA)
    assert c.get("/api/admin/providers").json() == []
    for call in (
        lambda: c.get(f"/api/admin/providers/{b_pid}"),
        lambda: c.put(f"/api/admin/providers/{b_pid}", json={"name": "x"}),
        lambda: c.post(f"/api/admin/providers/{b_pid}/deactivate"),
        lambda: c.post(f"/api/admin/providers/{b_pid}/activate"),
    ):
        assert call().status_code == 404
    assert c.get("/api/admin/providers/not-an-id").status_code == 404


def test_legacy_provider_skipped():
    repos = make_repos()
    legacy = asyncio.run(repos.scoped("services", TA, "provider", current_only=False).insert({"name": "Old"}))
    asyncio.run(seed_provider(repos, TA, schema_version=2))
    c = _client(repos)
    rows = c.get("/api/admin/providers").json()
    assert [r["name"] for r in rows] == ["Provider"]
    assert c.get(f"/api/admin/providers/{legacy}").status_code == 404
