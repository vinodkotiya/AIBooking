"""Tenant logo_url via PUT /api/admin/tenant and GET /api/me (Req 1.1, 1.2, 1.4, 1.5)."""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import AdminContext, get_current_admin, get_current_identity
from app.auth.identity import Identity
from app.db import get_repos
from app.routers import admin_tenant, me
from tests.conftest import make_repos
from tests.seed import seed_tenant

URL = "https://example.com/logo.png"


def _client():
    repos = make_repos()
    tenant_id = asyncio.run(seed_tenant(repos, "t", "Europe/Paris", name="T"))
    app = FastAPI()
    app.include_router(admin_tenant.router)
    app.include_router(me.router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tenant_id, ObjectId(), "admin")
    return TestClient(app), app, repos, tenant_id


def test_default_logo_is_null():
    c, *_ = _client()
    assert c.get("/api/admin/tenant").json()["logo_url"] is None


def test_set_then_clear_logo():
    c, *_ = _client()
    r = c.put("/api/admin/tenant", json={"logo_url": URL})
    assert r.status_code == 200 and r.json()["logo_url"] == URL
    assert c.get("/api/admin/tenant").json()["logo_url"] == URL
    for cleared in ("", None):
        c.put("/api/admin/tenant", json={"logo_url": URL})
        r = c.put("/api/admin/tenant", json={"logo_url": cleared})
        assert r.status_code == 200 and r.json()["logo_url"] is None


def test_logo_only_update_keeps_other_fields_and_other_updates_keep_logo():
    c, *_ = _client()
    r = c.put("/api/admin/tenant", json={"logo_url": URL})
    assert r.json()["timezone"] == "Europe/Paris" and r.json()["name"] == "T"
    r = c.put("/api/admin/tenant", json={"name": "New"})
    assert r.json()["logo_url"] == URL and r.json()["name"] == "New"


def test_invalid_logo_is_422_and_unchanged():
    c, *_ = _client()
    c.put("/api/admin/tenant", json={"logo_url": URL})
    for bad in ("http://example.com/a.png", "not a url", "https://" + "a" * 500 + ".com/x.png"):
        assert c.put("/api/admin/tenant", json={"logo_url": bad}).status_code == 422
    assert c.get("/api/admin/tenant").json()["logo_url"] == URL


def test_me_returns_logo_url():
    c, app, repos, tenant_id = _client()
    app.dependency_overrides[get_current_identity] = lambda: Identity(oid="o", email="a@b.com", name="A")
    from app.auth import dependencies as deps

    async def _user(_repos, _identity):
        return {"tenant_id": str(tenant_id), "role": "admin", "email": "a@b.com", "id": "u1"}

    app.dependency_overrides[get_current_identity] = lambda: Identity(oid="o", email="a@b.com", name="A")
    me.find_user_for_identity = _user  # type: ignore[assignment]
    try:
        assert c.get("/api/me").json()["tenant"]["logo_url"] is None
        c.put("/api/admin/tenant", json={"logo_url": URL})
        assert c.get("/api/me").json()["tenant"]["logo_url"] == URL
    finally:
        me.find_user_for_identity = deps.find_user_for_identity
