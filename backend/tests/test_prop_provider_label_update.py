"""Property 5: Rejected label leaves the tenant unchanged.

Feature: booking-cards-availability, Property 5: Rejected label leaves the tenant unchanged
**Validates: Requirements 6.3, 6.4, 6.5**
"""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin, get_current_identity
from app.auth.identity import Identity
from app.db import get_repos
from app.domain.models import validate_provider_label
from app.ratelimit import default_limiter
from app.repo.codec import from_item
from app.routers import admin_tenant, me, public
from tests.conftest import make_repos
from tests.seed import seed_tenant, seed_user

SLUG = "acme"


class _ResetClient(TestClient):
    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


def _make(label: str | None = None):
    repos = make_repos()

    async def seed():
        tid = await seed_tenant(repos, SLUG, "Europe/Paris", name="T")
        await seed_user(repos, tid, "a@b.com", oid="oid-1")
        return tid

    tid = asyncio.run(seed())
    app = FastAPI()
    app.include_router(admin_tenant.router)
    app.include_router(me.router)
    app.include_router(public.router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tid, ObjectId(), "admin")
    app.dependency_overrides[get_current_identity] = lambda: Identity(
        oid="oid-1", email="a@b.com", name="Ann"
    )
    return _ResetClient(app), repos, tid


def _raw(repos, tid) -> dict:
    return from_item(asyncio.run(repos.tenants.read_item(str(tid), str(tid))))


_letters = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=10)
invalid_labels = st.one_of(
    # contains a digit
    st.tuples(_letters, st.sampled_from("0123456789"), _letters).map(lambda t: "".join(t)),
    # contains a symbol
    st.tuples(_letters, st.sampled_from("!@#$%^&*()_+=[]{}<>/\\|.,;:?~`\"€"), _letters).map(
        lambda t: "".join(t)
    ),
    # too long (31+ letters)
    st.integers(min_value=31, max_value=60).map(lambda n: "a" * n),
    # blank or no letter
    st.sampled_from(["", " ", "   ", "\t", "\n", "-", "'", " - ", "--"]),
)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(label=invalid_labels)
def test_property_5_rejected_label_leaves_tenant_unchanged(label):
    """Feature: booking-cards-availability, Property 5: Rejected label leaves the tenant unchanged"""
    client, repos, tid = _make()
    before_raw = _raw(repos, tid)
    before = client.get("/api/admin/tenant").json()

    resp = client.put("/api/admin/tenant", json={"provider_label": label})

    assert resp.status_code == 422
    assert _raw(repos, tid) == before_raw
    assert client.get("/api/admin/tenant").json() == before


def test_label_only_put_succeeds_and_is_returned_everywhere():
    client, _repos, _tid = _make()
    resp = client.put("/api/admin/tenant", json={"provider_label": "  Consultant "})
    assert resp.status_code == 200
    assert resp.json()["provider_label"] == "Consultant"
    assert client.get("/api/admin/tenant").json()["provider_label"] == "Consultant"
    assert client.get(f"/api/public/tenants/{SLUG}").json()["provider_label"] == "Consultant"
    assert client.get("/api/me").json()["tenant"]["provider_label"] == "Consultant"


def test_label_defaults_to_provider_when_absent():
    client, repos, tid = _make()
    assert "provider_label" not in _raw(repos, tid)
    assert client.get("/api/admin/tenant").json()["provider_label"] == "Provider"
    assert client.get("/api/me").json()["tenant"]["provider_label"] == "Provider"
    assert client.get(f"/api/public/tenants/{SLUG}").json()["provider_label"] == "Provider"


def test_validator_accepts_apostrophes_and_hyphens():
    assert validate_provider_label(" Nurse-Practitioner ") == "Nurse-Practitioner"
    assert validate_provider_label("Doctor’s aide") == "Doctor’s aide"
