"""Property test for tenant contact field validation.

Feature: manage-booking-emails
"""
from __future__ import annotations

import asyncio
import re

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.domain.validation import is_valid_email
from app.routers.admin_tenant import router as admin_router
from tests.conftest import make_repos
from tests.seed import seed_tenant

TENANT = ObjectId()
SETTINGS = settings(max_examples=100, deadline=None, suppress_health_check=list(HealthCheck))
PHONE_RE = re.compile(r"[0-9 +\-().]{3,30}")


def _client():
    repos = make_repos()
    asyncio.run(seed_tenant(repos, "acme", "UTC", tenant_id=TENANT, name="Acme"))
    app = FastAPI()
    app.include_router(admin_router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


phones = st.one_of(
    st.text(alphabet="0123456789 +-().", max_size=40),
    st.text(max_size=40),
    st.sampled_from(["", "   ", "12", "+1 (604) 555-0100", "abc"]),
)
local = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789._-", min_size=1, max_size=20)
valid_email = st.builds(lambda a, b: f"{a}@{b}.com", local, st.text(alphabet="abcdefgh", min_size=1, max_size=10))
emails = st.one_of(
    valid_email,
    st.text(max_size=300),
    st.sampled_from(["", "   ", "a@b", "no-at.com", "a b@c.com"]),
)
cutoffs = st.one_of(
    st.integers(min_value=-5, max_value=800),
    st.integers(),
    st.floats(allow_nan=False, allow_infinity=False),
    st.text(max_size=5),
    st.booleans(),
)


# Feature: manage-booking-emails, Property 7: Tenant contact field validation
@SETTINGS
@given(phones)
def test_property_7_business_phone(value):
    client = _client()
    r = client.put("/api/admin/tenant", json={"business_phone": value})
    t = value.strip()
    if t == "":
        assert r.status_code == 200
        assert r.json()["business_phone"] is None
    elif PHONE_RE.fullmatch(t):
        assert r.status_code == 200
        assert client.get("/api/admin/tenant").json()["business_phone"] == t
    else:
        assert r.status_code == 422
        assert client.get("/api/admin/tenant").json()["business_phone"] is None


# Feature: manage-booking-emails, Property 7: Tenant contact field validation
@SETTINGS
@given(emails)
def test_property_7_business_email(value):
    client = _client()
    r = client.put("/api/admin/tenant", json={"business_email": value})
    t = value.strip()
    if t == "":
        assert r.status_code == 200
        assert r.json()["business_email"] is None
    elif is_valid_email(t):
        assert r.status_code == 200
        assert client.get("/api/admin/tenant").json()["business_email"] == t
    else:
        assert r.status_code == 422
        assert client.get("/api/admin/tenant").json()["business_email"] is None


# Feature: manage-booking-emails, Property 7: Tenant contact field validation
@SETTINGS
@given(cutoffs)
def test_property_7_cutoff_hours(value):
    client = _client()
    assert client.get("/api/admin/tenant").json()["cancellation_cutoff_hours"] == 24
    r = client.put("/api/admin/tenant", json={"cancellation_cutoff_hours": value})
    ok = isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 720
    if ok:
        assert r.status_code == 200
        assert client.get("/api/admin/tenant").json()["cancellation_cutoff_hours"] == value
    else:
        assert r.status_code == 422
        assert client.get("/api/admin/tenant").json()["cancellation_cutoff_hours"] == 24
