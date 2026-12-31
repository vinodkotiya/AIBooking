"""Admin availability router, provider-owned (Requirements 4.2, 4.5)."""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_availability import router
from tests.conftest import make_repos
from tests.seed import seed_provider

TENANT_A, TENANT_B = ObjectId(), ObjectId()


def _setup():
    repos = make_repos()
    pa = asyncio.run(seed_provider(repos, TENANT_A, name="a"))
    pb = asyncio.run(seed_provider(repos, TENANT_B, name="b"))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT_A, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app), pa, pb


def _body(pid):
    return {"provider_id": str(pid), "date": "2025-01-06", "start_time": "09:00",
            "end_time": "10:00", "type": "blocked"}


def test_create_list_filter_delete():
    client, pa, _ = _setup()
    resp = client.post("/api/admin/availability", json=_body(pa))
    assert resp.status_code == 201, resp.text
    eid = resp.json()["id"]
    assert resp.json()["provider_id"] == str(pa)
    assert len(client.get("/api/admin/availability", params={"provider_id": str(pa)}).json()) == 1
    assert client.get("/api/admin/availability", params={"provider_id": str(ObjectId())}).json() == []
    assert client.delete(f"/api/admin/availability/{eid}").status_code == 204
    assert client.delete(f"/api/admin/availability/{eid}").status_code == 404
    assert client.get("/api/admin/availability").json() == []


def test_post_other_tenant_or_unknown_provider_404():
    client, _, pb = _setup()
    assert client.post("/api/admin/availability", json=_body(pb)).status_code == 404
    assert client.post("/api/admin/availability", json=_body(ObjectId())).status_code == 404


def test_post_requires_provider_id():
    client, pa, _ = _setup()
    body = _body(pa)
    del body["provider_id"]
    assert client.post("/api/admin/availability", json=body).status_code == 422


def test_weekly_hours_routes_removed():
    client, pa, _ = _setup()
    for path in ("services", "providers"):
        assert client.put(f"/api/admin/{path}/{pa}/weekly-hours", json={"weekly_hours": []}).status_code in (404, 405)
