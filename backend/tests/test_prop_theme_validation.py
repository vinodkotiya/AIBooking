"""Property test for theme validation on PUT /api/admin/tenant."""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_tenant import router
from tests.conftest import make_repos
from tests.seed import seed_tenant

VALID_THEMES = {"neutral", "wellness", "warm"}


def _make_client():
    repos = make_repos()
    tenant_id = asyncio.run(seed_tenant(repos, "t", "Europe/Paris", name="T"))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tenant_id, ObjectId(), "admin")
    return TestClient(app)


theme_inputs = st.one_of(
    st.sampled_from(sorted(VALID_THEMES)),
    st.sampled_from(["Neutral", "WELLNESS", " warm", "wellness ", "warm\n", "neutral\x00", "", " ", "dark", "other"]),
    st.sampled_from(sorted(VALID_THEMES)).flatmap(
        lambda t: st.sampled_from([t + "x", "x" + t, t.upper(), t.title(), " " + t, t + " ", t[:-1]])
    ),
    st.text(max_size=30),
)


# Feature: shadcn-ui-redesign, Property 1: Theme validation
@settings(max_examples=100, deadline=None)
@given(s=theme_inputs)
def test_theme_validation(s: str):
    """**Validates: Requirements 2.1, 2.2**"""
    client = _make_client()
    before = client.get("/api/admin/tenant").json()
    resp = client.put("/api/admin/tenant", json={"theme": s})
    after = client.get("/api/admin/tenant").json()
    if s in VALID_THEMES:
        assert resp.status_code == 200
        assert after["theme"] == s
    else:
        assert resp.status_code == 422
        assert after == before
