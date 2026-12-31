"""hide_price persists end to end: POST/PUT -> stored item -> admin response -> public response.

Feature: public-500-hideprice, Property 1 (bug condition exploration, hide_price)
**Validates: Requirements 1.3, 1.4, 2.3, 2.4**
"""
from __future__ import annotations

import asyncio
from decimal import Decimal

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.ratelimit import default_limiter
from app.routers import admin_services, public
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_tenant

DURATIONS = [15, 30, 45, 60, 90, 120]

rows_st = st.lists(
    st.tuples(
        st.sampled_from(DURATIONS),
        st.decimals(min_value=0, max_value=500, places=2),
        st.booleans(),
    ),
    min_size=1,
    max_size=6,
    unique_by=lambda t: t[0],
)


def _rows(rows):
    return [
        {"duration_minutes": d, "price": str(p), "hide_price": h} for d, p, h in rows
    ]


def _norm(stored_rows):
    return {int(r["duration_minutes"]): bool(r.get("hide_price", False)) for r in stored_rows}


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(first=rows_st, second=rows_st)
def test_hide_price_persists_through_post_put_and_public(first, second):
    default_limiter.reset()
    repos = make_repos()
    tid = asyncio.run(seed_tenant(repos, "acme", tz="UTC"))
    pid = asyncio.run(
        seed_provider(repos, tid, name="P", buffer_minutes=0, active=True, schema_version=2)
    )
    app = FastAPI()
    app.include_router(admin_services.router)
    app.include_router(public.router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tid, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    client = TestClient(app)

    def body(rows):
        return {
            "provider_id": str(pid),
            "name": "Consult",
            "booking_type": "free",
            "session_type": "online",
            "meeting_link": "https://meet.example/x",
            "duration_prices": _rows(rows),
        }

    def check(rows, admin_json, sid):
        expected = {d: h for d, _, h in rows}
        # admin response echoes
        assert _norm(admin_json["duration_prices"]) == expected, ("admin response", admin_json)
        # stored item
        stored = asyncio.run(repos.scoped("services", tid, "service").get(ObjectId(sid)))
        assert _norm(stored["duration_prices"]) == expected, ("stored item", stored)
        # public response
        pub = client.get(f"/api/public/tenants/acme/providers/{pid}/services")
        assert pub.status_code == 200, pub.text
        svc = next(s for s in pub.json() if s["id"] == sid)
        by_d = {r["duration_minutes"]: r for r in svc["duration_prices"]}
        assert set(by_d) == set(expected)
        for d, _, hide in rows:
            r = by_d[d]
            assert r["hide_price"] is hide, ("public hide_price", r)
            if hide:
                assert r["price"] is None, ("public price", r)
            else:
                assert r["price"] is not None

    r = client.post("/api/admin/services", json=body(first))
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    check(first, r.json(), sid)

    u = client.put(f"/api/admin/services/{sid}", json=body(second))
    assert u.status_code == 200, u.text
    check(second, u.json(), sid)
