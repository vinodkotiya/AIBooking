"""Property test for idempotent onboarding.

Feature: self-service-signin, Property 7: Onboarding is idempotent
**Validates: Requirements 7.1, 14.3**
"""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.auth.identity import Identity
from app.db import get_repos
from app.auth.dependencies import get_current_identity
from app.domain.models import Tenant
from app.ratelimit import get_onboarding_limiter
from app.repo.registry import normalize_email
from app.routers import onboarding as onboarding_router
from app.tenancy.onboarding import onboard
from app.tenancy.provisioning import create_tenant, create_user
from tests.fakes_onboarding import make_onboarding_repos, snapshot

_word = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=12)
_identities = st.builds(
    lambda oid, local, name: Identity(oid=f"oid-{oid}", email=f"{local}@example.com", name=name),
    _word,
    _word,
    st.one_of(st.none(), st.text(alphabet="abcdefghij KLMN-", min_size=1, max_size=30)),
)
_tz = st.one_of(st.none(), st.sampled_from(["UTC", "Europe/Paris", "Not/AZone", ""]))
# "onboarded": created through onboard(); "seeded_oid": admin with the real oid;
# "seeded_no_oid": admin without an oid (matched by email, stored with the unset sentinel).
_origin = st.sampled_from(["onboarded", "seeded_oid", "seeded_no_oid"])


async def _seed(repos, identity: Identity, slug: str, with_oid: bool) -> None:
    tid, uid = ObjectId(), ObjectId()
    await create_tenant(
        repos,
        Tenant(_id=tid, name="Seeded Co", tenant_slug=slug, timezone="UTC").model_dump(by_alias=True),
    )
    user = {"_id": uid, "tenant_id": tid, "email": identity.email, "role": "admin"}
    if with_oid:
        user["oid"] = identity.oid
    await create_user(repos, user)


async def _prepare(origin: str, identity: Identity, tz):
    repos = make_onboarding_repos()
    first = None
    if origin == "onboarded":
        first = await onboard(repos, identity, tz)
        assert first.created is True
    else:
        await _seed(repos, identity, "seeded-co", with_oid=(origin == "seeded_oid"))
    return repos, first


@settings(max_examples=100, deadline=None)
@given(identity=_identities, tz=_tz, origin=_origin, repeats=st.integers(min_value=1, max_value=5))
def test_onboard_repeat_is_idempotent(identity, tz, origin, repeats):
    """Feature: self-service-signin, Property 7: Onboarding is idempotent"""

    async def run():
        repos, first = await _prepare(origin, identity, tz)
        before = snapshot(repos)
        ref = None
        for _ in range(repeats):
            res = await onboard(repos, identity, tz)
            assert res.created is False
            assert snapshot(repos) == before
            if first is not None:
                assert str(res.tenant["_id"]) == str(first.tenant["_id"])
                assert str(res.user["_id"]) == str(first.user["_id"])
            if ref is None:
                ref = res
            assert str(res.tenant["_id"]) == str(ref.tenant["_id"])
            assert str(res.user["_id"]) == str(ref.user["_id"])
            assert str(res.user["tenant_id"]) == str(res.tenant["_id"])
            assert normalize_email(res.user["email"]) == normalize_email(identity.email)
        assert snapshot(repos) == before

    asyncio.run(run())


@settings(max_examples=100, deadline=None)
@given(identity=_identities, tz=_tz, origin=_origin, repeats=st.integers(min_value=1, max_value=4))
def test_route_repeat_returns_200_not_201(identity, tz, origin, repeats):
    """Feature: self-service-signin, Property 7: Onboarding is idempotent (route)"""
    limiter = get_onboarding_limiter()
    limiter.reset()
    try:
        repos = make_onboarding_repos()
        app = FastAPI()
        app.include_router(onboarding_router.router)
        app.dependency_overrides[get_repos] = lambda: repos
        app.dependency_overrides[get_current_identity] = lambda: identity
        client = TestClient(app)
        body = {} if tz is None else {"timezone": tz}

        if origin == "onboarded":
            r0 = client.post("/api/onboarding", json=body)
            assert r0.status_code == 201
            first = r0.json()
        else:
            asyncio.run(_seed(repos, identity, "seeded-co", with_oid=(origin == "seeded_oid")))
            first = None

        before = snapshot(repos)
        ref = None
        for _ in range(repeats):
            r = client.post("/api/onboarding", json=body)
            assert r.status_code == 200
            b = r.json()
            if first is not None:
                assert b == first
            if ref is None:
                ref = b
            assert b["tenant"]["id"] == ref["tenant"]["id"]
            assert b["user"]["id"] == ref["user"]["id"]
            assert snapshot(repos) == before
    finally:
        limiter.reset()
