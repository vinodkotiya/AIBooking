"""Property test for onboarding failure cleanup and retry.

Feature: self-service-signin, Property 9: Failed onboarding leaves nothing behind and can be retried
**Validates: Requirements 9.1, 9.2, 9.3**
"""
from __future__ import annotations

import asyncio
import copy

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.auth.dependencies import get_current_identity
from app.auth.identity import Identity
from app.db import get_repos
from app.ratelimit import get_onboarding_limiter
from app.routers import onboarding as onboarding_router
from app.tenancy.onboarding import OnboardingFailed, onboard
from tests.fakes_onboarding import (
    STEPS,
    _docs,
    inject_failure,
    make_onboarding_repos,
    snapshot,
)

_names = st.sampled_from(["Ann Lee", "Bob", "ann-lee", "Cafe Uno", "Admin", "Zoë Ünï", "x"])
_others = st.lists(st.tuples(_names, st.integers(0, 3)), max_size=6)


def _target(name, n=99):
    return Identity(oid="target-oid", email="target@example.com", name=name)


def _seed(repos, others):
    for i, (name, _) in enumerate(others):
        ident = Identity(oid=f"other-{i}", email=f"other{i}@example.com", name=name)
        asyncio.run(onboard(repos, ident, None))


def _full(repos):
    return {
        "t": copy.deepcopy(_docs(repos.tenants)),
        "u": copy.deepcopy(_docs(repos.users)),
        "r": copy.deepcopy(_docs(repos.registry)),
    }


@pytest.fixture(autouse=True)
def _reset_limiter():
    get_onboarding_limiter().reset()
    yield
    get_onboarding_limiter().reset()


@settings(max_examples=100, deadline=None)
@given(
    step=st.sampled_from(sorted(STEPS)),
    name=st.one_of(st.none(), _names),
    others=_others,
    tz=st.one_of(st.none(), st.just("Europe/Paris")),
)
def test_failed_onboarding_leaves_nothing_behind_and_can_be_retried(step, name, others, tz):
    """Feature: self-service-signin, Property 9: Failed onboarding leaves nothing behind and can be retried"""
    ident = _target(name)

    # Reference: first attempt on the pre-failure state (identically seeded repos).
    ref = make_onboarding_repos()
    _seed(ref, others)
    expected = asyncio.run(onboard(ref, ident, tz))

    repos = make_onboarding_repos()
    _seed(repos, others)
    before_snap, before_full = snapshot(repos), _full(repos)

    inject_failure(repos, step)
    with pytest.raises(OnboardingFailed):
        asyncio.run(onboard(repos, ident, tz))
    assert snapshot(repos) == before_snap
    assert _full(repos) == before_full

    retry = asyncio.run(onboard(repos, ident, tz))
    assert retry.created is True
    assert retry.tenant["tenant_slug"] == expected.tenant["tenant_slug"]
    assert retry.tenant["name"] == expected.tenant["name"]
    assert retry.tenant["timezone"] == expected.tenant["timezone"]
    assert retry.user["role"] == "admin"


@settings(max_examples=100, deadline=None)
@given(step=st.sampled_from(sorted(STEPS)), others=_others)
def test_route_failure_is_500_with_fixed_body_and_no_leftovers(step, others):
    """Feature: self-service-signin, Property 9: Failed onboarding leaves nothing behind and can be retried"""
    get_onboarding_limiter().reset()
    repos = make_onboarding_repos()
    _seed(repos, others)
    before = _full(repos)
    ident = _target("Ann Lee")

    app = FastAPI()
    app.include_router(onboarding_router.router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_identity] = lambda: ident
    client = TestClient(app, raise_server_exceptions=False)

    inject_failure(repos, step, RuntimeError("SECRET-internal-detail"))
    r = client.post("/api/onboarding")
    assert r.status_code == 500
    assert r.json() == {"detail": "Onboarding failed"}
    assert "SECRET" not in r.text
    assert _full(repos) == before

    r2 = client.post("/api/onboarding")
    assert r2.status_code == 201
