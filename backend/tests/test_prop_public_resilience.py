"""Bug condition exploration: public reads never return a bare 500.

Feature: public-500-hideprice, Property 1: Bug Condition
**Validates: Requirements 1.1, 1.2, 2.1, 2.2**

Expected to FAIL on unfixed code (KeyError: 'timezone', uncaught ClientAuthenticationError).
"""
from __future__ import annotations

import asyncio
from unittest.mock import patch

from azure.core.exceptions import ClientAuthenticationError, ServiceRequestError
from azure.cosmos.exceptions import CosmosHttpResponseError
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.main import create_app
from app.db import get_repos
from app.ratelimit import default_limiter
from app.repo.registry import Registry
from app.tenancy.provisioning import create_tenant
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service_v2

KEYS = {"name", "tenant_slug", "timezone", "currency", "theme", "provider_label", "logo_url"}
SLUG = "acme"


def _client(repos, raise_exc: bool) -> TestClient:
    default_limiter.reset()
    app = create_app()
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app, raise_server_exceptions=raise_exc)


def _assert_503_json(resp):
    assert resp.status_code == 503, f"{resp.status_code} {resp.text!r}"
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.json() == {"detail": "Service temporarily unavailable"}


def _infra_errors():
    return st.one_of(
        st.just(ClientAuthenticationError("expired token")),
        st.sampled_from([429, 500, 503]).map(
            lambda c: CosmosHttpResponseError(status_code=c, message="cosmos failure")
        ),
        st.just(ServiceRequestError("network down")),
    )


# (a) Cosmos / credential failures -> JSON 503


@settings(max_examples=30, deadline=None)
@given(
    exc=_infra_errors(),
    path=st.sampled_from(["", "/providers"]),
    raise_exc=st.booleans(),
)
def test_registry_failure_yields_json_503(exc, path, raise_exc):
    repos = make_repos()
    asyncio.run(create_tenant(repos, {"name": "Acme", "tenant_slug": SLUG, "timezone": "UTC"}))

    async def boom(self, slug):
        raise exc

    with patch.object(Registry, "find_tenant_by_slug", boom):
        resp = _client(repos, raise_exc).get(f"/api/public/tenants/{SLUG}{path}")
    _assert_503_json(resp)


@settings(max_examples=30, deadline=None)
@given(exc=_infra_errors(), raise_exc=st.booleans())
def test_services_query_failure_yields_json_503(exc, raise_exc):
    repos = make_repos()
    asyncio.run(create_tenant(repos, {"name": "Acme", "tenant_slug": SLUG, "timezone": "UTC"}))

    def boom(*args, **kwargs):
        raise exc

    with patch.object(repos.services, "query_items", boom):
        resp = _client(repos, raise_exc).get(f"/api/public/tenants/{SLUG}/providers")
    _assert_503_json(resp)


# (b) tenant docs missing name and/or timezone -> 200 with exact key set


@settings(max_examples=30, deadline=None)
@given(
    drop_name=st.booleans(),
    drop_tz=st.booleans(),
    path=st.sampled_from(["", "/providers"]),
)
def test_tenant_missing_name_or_timezone_is_200(drop_name, drop_tz, path):
    tenant = {"name": "Acme", "tenant_slug": SLUG, "timezone": "UTC"}
    if not (drop_name or drop_tz):
        drop_tz = True  # always exercise the bug condition
    if drop_name:
        del tenant["name"]
    if drop_tz:
        del tenant["timezone"]
    repos = make_repos()
    asyncio.run(create_tenant(repos, tenant))

    resp = _client(repos, False).get(f"/api/public/tenants/{SLUG}{path}")
    assert resp.status_code == 200, f"{resp.status_code} {resp.text!r}"
    if path == "":
        assert set(resp.json()) == KEYS
    else:
        assert resp.json() == []


# (c) provider docs with junk weekly_hours -> listed with availability []

junk_entries = st.one_of(
    st.integers(),
    st.text(max_size=8),
    st.none(),
    st.lists(st.integers(), max_size=2),
    st.dictionaries(st.text(max_size=5), st.one_of(st.none(), st.integers(), st.text(max_size=5)), max_size=3),
    st.fixed_dictionaries({"weekday": st.text(max_size=3), "start": st.integers(), "end": st.none()}),
)
# Scalar/dict weekly_hours fail Provider validation and are skipped by parse_or_skip
# (preserved, req 3.7), so the bug condition is a list with malformed entries.
junk_weekly_hours = st.lists(junk_entries, min_size=1, max_size=4)


@settings(max_examples=40, deadline=None)
@given(weekly_hours=junk_weekly_hours, raise_exc=st.booleans())
def test_junk_weekly_hours_provider_listed_with_empty_availability(weekly_hours, raise_exc):
    repos = make_repos()

    async def setup():
        tid = await create_tenant(
            repos, {"name": "Acme", "tenant_slug": SLUG, "timezone": "UTC"}
        )
        pid = await seed_provider(repos, tid, name="P", weekly_hours=weekly_hours)
        await seed_service_v2(repos, tid, pid)
        return pid

    pid = asyncio.run(setup())
    resp = _client(repos, raise_exc).get(f"/api/public/tenants/{SLUG}/providers")
    assert resp.status_code == 200, f"{resp.status_code} {resp.text!r}"
    body = resp.json()
    # Provider validation (parse_or_skip, req 3.7) may skip the doc; if it is listed,
    # its availability must be [] (never a 500).
    assert [p["id"] for p in body] in ([], [str(pid)])
    assert all(p["availability"] == [] for p in body)
