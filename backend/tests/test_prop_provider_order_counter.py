"""Property tests for provider display order and booking counter.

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
from app.domain.schema import sort_providers
from app.routers.admin_providers import router as admin_router
from app.routers.public import router as public_router
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service_v2, seed_tenant

TENANT = ObjectId()
SETTINGS = settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))

names = st.text(alphabet=st.characters(whitelist_categories=("Lu", "Ll")), min_size=1, max_size=6)
orders = st.one_of(st.none(), st.integers(0, 9999))


def _env():
    repos = make_repos()
    asyncio.run(seed_tenant(repos, "acme", "UTC", tenant_id=TENANT, name="Acme"))
    app = FastAPI()
    app.include_router(admin_router)
    app.include_router(public_router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return repos, TestClient(app)


def _stored(repos, pid):
    return asyncio.run(repos.scoped("services", TENANT, "provider").get(pid))


# Feature: booking-email-order-counter, Property 16: Provider ordering
@SETTINGS
@given(st.lists(st.tuples(orders, names), max_size=12))
def test_property_16_sort_providers(items):
    docs = [{"_id": ObjectId(), "name": n, **({} if o is None else {"display_order": o})} for o, n in items]
    out = sort_providers(docs)
    assert sorted(map(id, out)) == sorted(map(id, docs))
    keys = [(d.get("display_order") or 0, d["name"].casefold(), str(d["_id"])) for d in out]
    assert keys == sorted(keys)
    assert sort_providers(out) == out


# Feature: booking-email-order-counter, Property 16: Provider ordering (admin list, public allowlist)
@SETTINGS
@given(st.lists(st.tuples(orders, names), min_size=1, max_size=5))
def test_property_16_admin_order_and_public_fields(items):
    repos, client = _env()

    async def seed():
        for o, n in items:
            extra = {} if o is None else {"display_order": o}
            pid = await seed_provider(repos, TENANT, name=n, booking_count=3, **extra)
            await seed_service_v2(repos, TENANT, pid, name="S")

    asyncio.run(seed())
    rows = client.get("/api/admin/providers").json()
    keys = [(r["display_order"], r["name"].casefold(), r["id"]) for r in rows]
    assert keys == sorted(keys)
    assert len(rows) == len(items)
    pub = client.get("/api/public/tenants/acme/providers")
    assert pub.status_code == 200
    for p in pub.json():
        assert "display_order" not in p
        assert p["booking_count"] == 3


# Feature: booking-email-order-counter, Property 17: New provider display order
@SETTINGS
@given(st.lists(st.integers(0, 9999), max_size=6), orders)
def test_property_17_new_provider_order(existing, given_order):
    repos, client = _env()

    async def seed():
        for o in existing:
            await seed_provider(repos, TENANT, name="P", display_order=o)

    asyncio.run(seed())
    body = {"name": "New"} | ({} if given_order is None else {"display_order": given_order})
    r = client.post("/api/admin/providers", json=body)
    assert r.status_code == 201
    if given_order is not None:
        assert r.json()["display_order"] == given_order
    else:
        assert r.json()["display_order"] == (max(existing) + 10 if existing else 0)


bad_ints = st.one_of(
    st.integers(max_value=-1),
    st.integers(min_value=10000),
    st.floats(allow_nan=False, allow_infinity=False),
    st.text(max_size=5),
    st.booleans(),
)


# Feature: booking-email-order-counter, Property 18: Display order and counter validation
@SETTINGS
@given(
    st.sampled_from(["display_order", "booking_count"]),
    st.one_of(bad_ints, st.integers(max_value=-1)),
)
def test_property_18_validation(field, value):
    repos, client = _env()
    pid = asyncio.run(seed_provider(repos, TENANT, name="P", display_order=7, booking_count=4))
    before = _stored(repos, pid)
    r = client.put(f"/api/admin/providers/{pid}", json={"name": "Changed", field: value})
    if field == "booking_count" and isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return
    if field == "display_order" and isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 9999:
        return
    assert r.status_code == 422
    assert _stored(repos, pid) == before


# Feature: booking-email-order-counter, Property 21: Provider update preserves omitted fields
@SETTINGS
@given(
    st.integers(0, 9999),
    st.integers(0, 1000),
    st.integers(0, 1000),
    st.integers(0, 9999),
    st.integers(0, 1000),
)
def test_property_21_update_preserves_omitted(order, count, bumped, new_order, new_count):
    repos, client = _env()
    pid = asyncio.run(seed_provider(repos, TENANT, name="P", display_order=order, booking_count=count))
    # admin loaded the provider, then the counter changed
    client.get(f"/api/admin/providers/{pid}")
    asyncio.run(repos.scoped("services", TENANT, "provider").update(pid, {"booking_count": count + bumped}))
    r = client.put(f"/api/admin/providers/{pid}", json={"name": "Renamed", "weekly_hours": []})
    assert r.status_code == 200
    assert r.json()["booking_count"] == count + bumped
    assert r.json()["display_order"] == order
    r = client.put(
        f"/api/admin/providers/{pid}",
        json={"name": "Renamed", "display_order": new_order, "booking_count": new_count},
    )
    assert r.status_code == 200
    assert r.json()["display_order"] == new_order
    assert r.json()["booking_count"] == new_count
