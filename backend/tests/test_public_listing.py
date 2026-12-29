"""Property test for the public service listing scope.

Feature: multi-tenant-booking-mvp, Property 2: Public service listing is tenant-scoped and active-only
**Validates: Requirements 2.1, 9.6, 8.1, 8.2**
"""
from __future__ import annotations

import asyncio

from hypothesis import HealthCheck, given, settings, strategies as st

from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service, seed_tenant

SLUGS = ["alpha", "beta", "gamma"]

item_st = st.fixed_dictionaries(
    {
        "tenant": st.integers(min_value=0, max_value=len(SLUGS) - 1),
        "kind": st.sampled_from(["service", "provider"]),
        "active": st.booleans(),
    }
)



def make_client(repos):
    """TestClient on a bare app with only the public router (app.main is migrated separately)."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.db import get_repos
    from app.ratelimit import default_limiter
    from app.routers.public import router

    default_limiter.reset()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


async def _seed(repos, items):
    tenant_ids = [await seed_tenant(repos, slug, name=slug.title()) for slug in SLUGS]
    expected = {tid: set() for tid in tenant_ids}
    for n, i in enumerate(items):
        tid = tenant_ids[i["tenant"]]
        if i["kind"] == "provider":
            await seed_provider(repos, tid, name=f"item-{n}", active=i["active"])
        else:
            sid = await seed_service(
                repos,
                tid,
                name=f"item-{n}",
                description="d",
                session_type="in_person",
                meeting_link=None,
                location="Room 1",
                active=i["active"],
            )
            if i["active"]:
                expected[tid].add(str(sid))
    return tenant_ids, expected


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(items=st.lists(item_st, min_size=0, max_size=15))
def test_property_2_public_listing_scoped_and_active_only(items):
    """Feature: multi-tenant-booking-mvp, Property 2: Public service listing is tenant-scoped and active-only"""
    repos = make_repos()
    tenant_ids, expected = asyncio.run(_seed(repos, items))
    client = make_client(repos)

    for tid, slug in zip(tenant_ids, SLUGS):
        resp = client.get(f"/api/public/tenants/{slug}/services")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        returned = [s["id"] for s in body]
        assert len(returned) == len(set(returned))
        assert set(returned) == expected[tid]
        for s in body:
            assert "tenant_id" not in s
