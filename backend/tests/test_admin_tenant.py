"""Property tests for PUT /api/admin/tenant (timezone validation)."""
from __future__ import annotations

import asyncio
from zoneinfo import available_timezones

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db import get_repos
from app.routers.admin_tenant import router
from tests.conftest import make_repos
from tests.seed import seed_tenant

VALID_ZONES = sorted(available_timezones())
INITIAL_TZ = "Europe/Paris"
# "Factory" is a real tzdata entry that available_timezones() omits.
CANONICAL = frozenset(VALID_ZONES) | {"Factory"}
CANONICAL_FOLDED = frozenset(z.casefold() for z in CANONICAL)


def _make_client():
    repos = make_repos()
    tenant_id = asyncio.run(seed_tenant(repos, "t", INITIAL_TZ, name="T"))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tenant_id, ObjectId(), "admin")
    return TestClient(app)

# Mix of valid identifiers and arbitrary strings (some near-valid).
timezone_inputs = st.one_of(
    st.sampled_from(VALID_ZONES),
    st.sampled_from(VALID_ZONES).map(lambda z: z + "x"),
    st.sampled_from(VALID_ZONES).map(lambda z: z.lower()),
    st.text(max_size=40),
    st.sampled_from(["", " ", ".", "..", "../etc/passwd", "America", "Mars/Base", "UTC+5", "\x00"]),
)


# Feature: multi-tenant-booking-mvp, Property 23: Timezone validation
@settings(max_examples=100, deadline=None)
@given(tz=timezone_inputs)
def test_timezone_validation(tz: str):
    """**Validates: Requirements 14.1, 14.2**"""
    client = _make_client()
    resp = client.put("/api/admin/tenant", json={"timezone": tz})
    stored = client.get("/api/admin/tenant").json()["timezone"]
    if tz in CANONICAL:
        assert resp.status_code == 200
        assert resp.json()["timezone"] == tz
        assert stored == tz
    elif tz.casefold() in CANONICAL_FOLDED:
        # Case-insensitive filesystems (Windows) let ZoneInfo resolve wrong-case names;
        # either outcome is platform behaviour, but the store must match the response.
        assert resp.status_code in (200, 422)
        assert stored == (tz if resp.status_code == 200 else INITIAL_TZ)
    else:
        assert resp.status_code == 422
        assert stored == INITIAL_TZ


def test_update_name_only_strips_and_keeps_slug_and_timezone():
    """**Validates: Requirements 8.6, 11.5, 11.6**"""
    client = _make_client()
    resp = client.put(
        "/api/admin/tenant", json={"name": "  New Name  ", "tenant_slug": "hacked", "slug": "x"}
    )
    assert resp.status_code == 200
    body = client.get("/api/admin/tenant").json()
    assert body["name"] == "New Name"
    assert body["tenant_slug"] == "t"
    assert body["timezone"] == INITIAL_TZ


def test_update_name_and_timezone_together():
    """**Validates: Requirements 11.5, 14.2**"""
    client = _make_client()
    resp = client.put("/api/admin/tenant", json={"name": "Salon", "timezone": "Asia/Tokyo"})
    assert resp.status_code == 200
    assert resp.json()["name"] == "Salon"
    assert resp.json()["timezone"] == "Asia/Tokyo"


def test_update_rejects_bad_name_or_empty_body():
    """**Validates: Requirements 11.7**"""
    client = _make_client()
    for payload in ({}, {"name": ""}, {"name": "   "}, {"name": "x" * 101}, {"name": "ok", "timezone": "Nope/Zone"}):
        assert client.put("/api/admin/tenant", json=payload).status_code == 422
    assert client.put("/api/admin/tenant", json={"name": "x" * 100}).status_code == 200
    assert client.get("/api/admin/tenant").json()["name"] == "x" * 100


def test_currency_default_update_and_invalid_leaves_unchanged():
    """**Validates: Requirements 1.2, 1.3, 1.4**"""
    client = _make_client()
    assert client.get("/api/admin/tenant").json()["currency"] == "CAD"
    resp = client.put("/api/admin/tenant", json={"currency": "EUR"})
    assert resp.status_code == 200 and resp.json()["currency"] == "EUR"
    for bad in ("", "eur", "EURO", "12", "US$"):
        assert client.put("/api/admin/tenant", json={"currency": bad}).status_code == 422
    assert client.get("/api/admin/tenant").json()["currency"] == "EUR"


def test_theme_default_update_and_invalid_leaves_unchanged():
    """**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.7**"""
    client = _make_client()
    assert client.get("/api/admin/tenant").json()["theme"] == "neutral"
    resp = client.put("/api/admin/tenant", json={"theme": "wellness"})
    assert resp.status_code == 200 and resp.json()["theme"] == "wellness"
    for bad in ("", "Warm", "dark", "other"):
        assert client.put("/api/admin/tenant", json={"theme": bad}).status_code == 422
    assert client.get("/api/admin/tenant").json()["theme"] == "wellness"
    assert client.put("/api/admin/tenant", json={"theme": "warm"}).json()["theme"] == "warm"
