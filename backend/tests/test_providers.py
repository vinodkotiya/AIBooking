"""Property test for provider deletion and validation.

Feature: multi-tenant-booking-mvp, Property 18: Provider deletion and validation
**Validates: Requirements 11.3, 11.4**
"""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_providers import router
from tests.conftest import make_repos
from tests.seed import seed_service

TENANT_A = ObjectId()

# Empty or whitespace-only names (Python str.isspace-style and common Unicode spaces).
blank_name_st = st.text(alphabet=" \t\n\r\u00a0\u2003\u3000", min_size=0, max_size=10)
valid_name_st = st.text(min_size=1, max_size=20).filter(lambda s: s.strip() != "")


def _client(repos):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT_A, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


def _providers(repos):
    return asyncio.run(repos.scoped("services", TENANT_A, "provider").list())


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(name=valid_name_st, n_services=st.integers(min_value=1, max_value=4), inactive=st.booleans())
def test_property_18_delete_referenced_provider_returns_409(name, n_services, inactive):
    """Feature: multi-tenant-booking-mvp, Property 18: Provider deletion and validation"""
    repos = make_repos()
    client = _client(repos)

    resp = client.post("/api/admin/providers", json={"name": name})
    assert resp.status_code == 201, resp.text
    pid = resp.json()["id"]

    async def seed():
        for i in range(n_services):
            await seed_service(
                repos, TENANT_A, provider_id=ObjectId(pid), active=not (inactive and i == 0)
            )

    asyncio.run(seed())

    before = _providers(repos)
    resp = client.delete(f"/api/admin/providers/{pid}")
    assert resp.status_code == 409, resp.text
    assert _providers(repos) == before
    assert len(before) == 1 and str(before[0]["_id"]) == pid


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(name=blank_name_st, image_url=st.one_of(st.none(), st.just("https://example.com/a.png")))
def test_property_18_blank_provider_name_returns_422(name, image_url):
    """Feature: multi-tenant-booking-mvp, Property 18: Provider deletion and validation"""
    repos = make_repos()
    client = _client(repos)

    resp = client.post("/api/admin/providers", json={"name": name, "image_url": image_url})
    assert resp.status_code == 422, resp.text
    assert _providers(repos) == []
