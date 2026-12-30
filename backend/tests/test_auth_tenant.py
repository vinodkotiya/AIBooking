"""Property test for tenant derivation in get_current_admin.

Feature: multi-tenant-booking-mvp, Property 14: Tenant derives from the user record only
**Validates: Requirements 8.4, 8.5, 8.6**
"""
from __future__ import annotations

import asyncio

from bson import ObjectId
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import get_current_admin, get_current_identity
from tests.conftest import make_repos
from tests.seed import seed_user

OIDS = [f"oid-{i}" for i in range(6)]
EMAILS = [f"user{i}@example.com" for i in range(6)]


class StubValidator:
    def __init__(self, claims: dict):
        self._claims = claims

    async def validate(self, token: str) -> dict:
        return dict(self._claims)


@st.composite
def scenarios(draw):
    n = draw(st.integers(0, 5))
    oid_idx = draw(st.permutations(range(6)))
    email_idx = draw(st.permutations(range(6)))
    users = []
    for i in range(n):
        users.append(
            {
                "_id": ObjectId(),
                "tenant_id": ObjectId(),
                "oid": OIDS[oid_idx[i]] if draw(st.booleans()) else None,
                "email": EMAILS[email_idx[i]],
                "role": "admin",
            }
        )
    claim_oid = draw(st.one_of(st.none(), st.sampled_from(OIDS)))
    claim_email = draw(st.one_of(st.none(), st.sampled_from(EMAILS)))
    email_key = draw(st.sampled_from(["email", "preferred_username"]))
    upper = draw(st.booleans())
    tids = draw(st.lists(st.one_of(st.uuids().map(str), st.text(max_size=8), st.none()), min_size=2, max_size=2))
    return users, claim_oid, claim_email, email_key, upper, tids


def _expected(users, claim_oid, claim_email):
    if claim_oid is not None:
        for u in users:
            if u["oid"] == claim_oid:
                return u
    if claim_email is not None:
        for u in users:
            if u["email"] == claim_email.lower():
                return u
    return None


async def _resolve(users, claims):
    repos = make_repos()
    for u in users:
        await seed_user(repos, u["tenant_id"], u["email"], u["oid"])
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")
    try:
        identity = await get_current_identity(creds=creds, validator=StubValidator(claims))
        ctx = await get_current_admin(identity=identity, repos=repos)
        return ctx.tenant_id, None
    except HTTPException as e:
        return None, e.status_code


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(scenarios())
def test_property_14_tenant_derives_from_user_record_only(scn):
    """Feature: multi-tenant-booking-mvp, Property 14: Tenant derives from the user record only"""
    users, claim_oid, claim_email, email_key, upper, tids = scn
    results = []
    for tid in tids:
        claims = {"tid": tid}
        if claim_oid is not None:
            claims["oid"] = claim_oid
        if claim_email is not None:
            claims[email_key] = claim_email.upper() if upper else claim_email
        results.append(asyncio.run(_resolve(users, claims)))

    expected = _expected(users, claim_oid, claim_email)
    for tenant_id, status in results:
        if claim_oid is None or claim_email is None:
            # identity needs both oid and email (requirements 3.7, 3.8)
            assert (tenant_id, status) == (None, 401)
        elif expected is None:
            assert (tenant_id, status) == (None, 403)
        else:
            assert (tenant_id, status) == (expected["tenant_id"], None)
    assert results[0] == results[1]  # tid never changes the outcome
