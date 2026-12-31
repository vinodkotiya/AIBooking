"""Feature: provider-services-pricing, Property 7: Blocked period deletion is exact

**Validates: Requirements 4.5**
"""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_availability import router
from tests.conftest import make_repos
from tests.seed import seed_provider

TENANT = ObjectId()

entry_st = st.tuples(
    st.integers(0, 3),  # provider index
    st.integers(1, 28),  # day
    st.integers(0, 22),  # start hour
    st.sampled_from(["blocked", "available"]),
)
plan_st = st.tuples(st.lists(entry_st, min_size=1, max_size=8), st.integers(min_value=0))


def _snapshot(client):
    rows = client.get("/api/admin/availability").json()
    return {r["id"]: r for r in rows}


@settings(max_examples=100, deadline=None)
@given(plan=plan_st)
def test_blocked_period_deletion_is_exact(plan):
    """Feature: provider-services-pricing, Property 7: Blocked period deletion is exact"""
    entries, pick = plan
    repos = make_repos()
    providers = [asyncio.run(seed_provider(repos, TENANT, name=f"p{i}")) for i in range(4)]
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    client = TestClient(app)

    ids = []
    for p, day, hour, typ in entries:
        resp = client.post("/api/admin/availability", json={
            "provider_id": str(providers[p]), "date": f"2025-01-{day:02d}",
            "start_time": f"{hour:02d}:00", "end_time": f"{hour + 1:02d}:00", "type": typ,
        })
        assert resp.status_code == 201, resp.text
        ids.append(resp.json()["id"])

    before = _snapshot(client)
    assert set(before) == set(ids)
    target = ids[pick % len(ids)]

    assert client.delete(f"/api/admin/availability/{target}").status_code == 204

    after = _snapshot(client)
    expected = {k: v for k, v in before.items() if k != target}
    assert after == expected
    for p in providers:
        got = client.get("/api/admin/availability", params={"provider_id": str(p)}).json()
        assert {r["id"] for r in got} == {k for k, v in expected.items() if v["provider_id"] == str(p)}
