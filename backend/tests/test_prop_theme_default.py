"""Property 2: Default theme.

Feature: shadcn-ui-redesign, Property 2: Default theme
**Validates: Requirements 2.3**
"""
from __future__ import annotations

import asyncio
from zoneinfo import available_timezones

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin, get_current_identity
from app.auth.identity import Identity
from app.db import get_repos
from app.ratelimit import default_limiter
from app.routers import admin_tenant, me, public
from tests.conftest import make_repos
from app.tenancy.provisioning import create_tenant
from tests.seed import seed_user

ZONES = sorted(available_timezones())
SLUG = "acme"


class _ResetClient(TestClient):
    """TestClient that clears the rate limiter before every request."""

    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


names = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N"), max_codepoint=0x024F),
    min_size=1,
    max_size=30,
)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(name=names, tz=st.sampled_from(ZONES), currency=st.sampled_from(["CAD", "USD", "EUR", "GBP"]))
def test_property_2_default_theme(name, tz, currency):
    """Feature: shadcn-ui-redesign, Property 2: Default theme"""
    repos = make_repos()

    async def seed():
        # No theme field on the tenant document.
        tid = await create_tenant(
            repos, {"name": name, "tenant_slug": SLUG, "timezone": tz, "currency": currency}
        )
        await seed_user(repos, tid, "a@b.com", oid="oid-1")
        return tid

    tid = asyncio.run(seed())
    assert "theme" not in _raw_tenant(repos, tid)

    app = FastAPI()
    app.include_router(admin_tenant.router)
    app.include_router(me.router)
    app.include_router(public.router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tid, ObjectId(), "admin")
    app.dependency_overrides[get_current_identity] = lambda: Identity(
        oid="oid-1", email="a@b.com", name="Ann"
    )
    c = _ResetClient(app)

    r = c.get("/api/admin/tenant")
    assert r.status_code == 200
    assert r.json()["theme"] == "neutral"

    r = c.get("/api/me")
    assert r.status_code == 200
    assert r.json()["tenant"]["theme"] == "neutral"

    r = c.get(f"/api/public/tenants/{SLUG}")
    assert r.status_code == 200
    assert r.json()["theme"] == "neutral"


def _raw_tenant(repos, tid) -> dict:
    from app.repo.codec import from_item

    return from_item(asyncio.run(repos.tenants.read_item(str(tid), str(tid))))
