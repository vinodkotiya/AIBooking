"""Property 3: Theme update round trip.

Feature: shadcn-ui-redesign, Property 3: Theme update round trip
**Validates: Requirements 2.4, 2.5, 2.7**
"""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.ratelimit import default_limiter
from app.routers.admin_tenant import router as tenant_router
from app.routers.public import router as public_router
from tests.conftest import make_repos
from tests.seed import seed_tenant

THEMES = ["neutral", "wellness", "warm"]


class _ResetClient(TestClient):
    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


updates = st.lists(
    st.tuples(
        st.sampled_from(THEMES),
        st.fixed_dictionaries(
            {},
            optional={
                "name": st.sampled_from(["Alpha", "Beta", "Gamma"]),
                "currency": st.sampled_from(["CAD", "USD", "EUR"]),
                "timezone": st.sampled_from(["UTC", "America/Toronto", "Europe/Paris"]),
            },
        ),
    ),
    min_size=1,
    max_size=5,
)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(seq=updates)
def test_property_3_theme_update_round_trip(seq):
    """Feature: shadcn-ui-redesign, Property 3: Theme update round trip"""
    repos = make_repos()
    tid = asyncio.run(seed_tenant(repos, "acme", tz="UTC"))

    app = FastAPI()
    app.include_router(public_router)
    app.include_router(tenant_router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tid, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    c = _ResetClient(app)

    for theme, extra in seq:
        r = c.put("/api/admin/tenant", json={"theme": theme, **extra})
        assert r.status_code == 200, r.text
        assert r.json()["theme"] == theme
        assert c.get("/api/admin/tenant").json()["theme"] == theme
        assert c.get("/api/public/tenants/acme").json()["theme"] == theme

    last = seq[-1][0]
    assert c.get("/api/admin/tenant").json()["theme"] == last
    assert c.get("/api/public/tenants/acme").json()["theme"] == last
