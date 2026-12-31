"""Property test for tenant notification_email validation.

Feature: booking-email-order-counter
"""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.domain.validation import is_valid_email
from app.routers.admin_tenant import router as admin_router
from app.routers.public import router as public_router
from tests.conftest import make_repos
from tests.seed import seed_tenant

TENANT = ObjectId()
SETTINGS = settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))

local = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789._-", min_size=1, max_size=20)
valid = st.builds(lambda a, b: f"{a}@{b}.com", local, st.text(alphabet="abcdefgh", min_size=1, max_size=10))
padded = st.builds(lambda v, l, r: l + v + r, valid, st.sampled_from(["", " ", "  "]), st.sampled_from(["", " ", "\t"]))
candidates = st.one_of(padded, st.text(max_size=300), st.sampled_from(["", "   ", "a@b", "no-at.com", "a b@c.com"]))


# Feature: booking-email-order-counter, Property 23: Tenant notification email validation
@SETTINGS
@given(candidates)
def test_property_23_notification_email(value):
    repos = make_repos()
    asyncio.run(seed_tenant(repos, "acme", "UTC", tenant_id=TENANT, name="Acme"))
    app = FastAPI()
    app.include_router(admin_router)
    app.include_router(public_router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    client = TestClient(app)

    r = client.put("/api/admin/tenant", json={"notification_email": value})
    trimmed = value.strip()
    if trimmed == "":
        assert r.status_code == 200
        assert r.json()["notification_email"] is None
    elif len(trimmed) <= 254 and is_valid_email(trimmed):
        assert r.status_code == 200
        assert r.json()["notification_email"] == trimmed
        assert client.get("/api/admin/tenant").json()["notification_email"] == trimmed
    else:
        assert r.status_code == 422
        assert client.get("/api/admin/tenant").json()["notification_email"] is None
    pub = client.get("/api/public/tenants/acme")
    assert pub.status_code == 200
    assert "notification_email" not in pub.json()
