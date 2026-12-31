"""Property 4: Public tenant allowlist.

Feature: shadcn-ui-redesign, Property 4: Public tenant allowlist
**Validates: Requirements 2.6**
"""
from __future__ import annotations

import asyncio

from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from app.ratelimit import default_limiter
from app.routers.public import router
from app.tenancy.provisioning import create_tenant
from tests.conftest import make_repos

ALLOWED = {"name", "tenant_slug", "timezone", "currency", "theme", "provider_label", "logo_url"}
RESERVED = ALLOWED | {"id", "_id", "tenant_id", "pk", "type"}

SECRET_KEYS = [
    "admin_email", "payment_url", "stripe_secret", "api_key", "password",
    "oid", "schema_version", "webhook_secret", "_etag", "_ts",
]
extra_key = st.one_of(
    st.sampled_from(SECRET_KEYS),
    st.from_regex(r"[a-z][a-z0-9_]{0,15}", fullmatch=True),
).filter(lambda k: k not in RESERVED)
extra_fields = st.dictionaries(
    extra_key,
    st.one_of(st.text(max_size=20), st.integers(-1000, 1000), st.booleans(), st.none()),
    max_size=6,
)


def _client(repos):
    default_limiter.reset()
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


@settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(
    extras=extra_fields,
    theme=st.one_of(st.none(), st.sampled_from(["neutral", "ocean", "forest", "sunset"])),
    currency=st.one_of(st.none(), st.sampled_from(["CAD", "USD", "EUR", "GBP"])),
)
def test_public_tenant_keys_subset_of_allowlist(extras, theme, currency):
    """Feature: shadcn-ui-redesign, Property 4: Public tenant allowlist"""
    repos = make_repos()
    tenant = {"name": "Acme", "tenant_slug": "acme", "timezone": "UTC", **extras}
    if theme is not None:
        tenant["theme"] = theme
    if currency is not None:
        tenant["currency"] = currency
    asyncio.run(create_tenant(repos, tenant))

    resp = _client(repos).get("/api/public/tenants/acme")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) <= ALLOWED
    assert not (set(body) & set(extras))
