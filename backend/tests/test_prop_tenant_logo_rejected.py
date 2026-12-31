"""Property 2: Rejected tenant update leaves the tenant unchanged.

Feature: logo-hideprice-paylink, Property 2: Rejected tenant update leaves the tenant unchanged
**Validates: Requirements 1.3**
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
from app.repo.codec import from_item
from app.routers import admin_tenant
from tests.conftest import make_repos
from tests.seed import seed_tenant

SLUG = "acme"


class _ResetClient(TestClient):
    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


def _make():
    repos = make_repos()
    tid = asyncio.run(seed_tenant(repos, SLUG, "Europe/Paris", name="T"))
    app = FastAPI()
    app.include_router(admin_tenant.router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tid, ObjectId(), "admin")
    return _ResetClient(app), repos, tid


def _raw(repos, tid) -> dict:
    return from_item(asyncio.run(repos.tenants.read_item(str(tid), str(tid))))


_host = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=15)
_path = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789/._-", max_size=20)

invalid_logo_urls = st.one_of(
    # http scheme
    st.tuples(_host, _path).map(lambda t: f"http://{t[0]}.com/{t[1]}"),
    # ftp scheme
    st.tuples(_host, _path).map(lambda t: f"ftp://{t[0]}.com/{t[1]}"),
    # https without a host
    st.sampled_from(["https://", "https:///logo.png", "https://   ", "https:///"]),
    # too long (> 500 chars) with https scheme
    st.integers(min_value=0, max_value=200).map(
        lambda n: "https://example.com/" + "a" * (481 + n)
    ),
    # junk: non-blank text that does not start with https://
    st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz0123456789 :/._-", min_size=1, max_size=40
    ).filter(lambda s: s.strip() != "" and not s.strip().lower().startswith("https://")),
)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(logo=invalid_logo_urls)
def test_property_2_rejected_tenant_update_leaves_tenant_unchanged(logo):
    """Feature: logo-hideprice-paylink, Property 2: Rejected tenant update leaves the tenant unchanged"""
    client, repos, tid = _make()
    before_raw = _raw(repos, tid)
    before = client.get("/api/admin/tenant").json()

    resp = client.put("/api/admin/tenant", json={"logo_url": logo})

    assert resp.status_code == 422
    assert _raw(repos, tid) == before_raw
    assert client.get("/api/admin/tenant").json() == before
