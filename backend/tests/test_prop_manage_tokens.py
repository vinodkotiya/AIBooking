"""Property tests for manage tokens (Properties 2, 3, 4 at the ManageTokens level)."""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo.manage_tokens import (
    MANAGE_TTL,
    ManageTokens,
    expiry_for,
    hash_token,
    new_token,
    registry_key,
)
from tests.conftest import make_repos
from tests.seed import seed_booking, seed_provider, seed_service, seed_tenant

BASE = datetime(2026, 1, 22, 10, 0, tzinfo=timezone.utc)

ends = st.datetimes(
    min_value=datetime(2020, 1, 1), max_value=datetime(2040, 1, 1), timezones=st.just(timezone.utc)
)


async def _setup(slug: str = "acme", end: datetime = BASE, **fields):
    repos = make_repos()
    tid = await seed_tenant(repos, slug)
    svc = await seed_service(repos, tid)
    prov = await seed_provider(repos, tid)
    bid = await seed_booking(repos, tid, svc, prov, end - timedelta(minutes=30), end, **fields)
    return repos, tid, svc, prov, bid


# Feature: manage-booking-emails, Property 2: Token generation and storage
@settings(max_examples=100, deadline=None)
@given(n=st.integers(min_value=1, max_value=50), end=ends)
def test_property_2_token_generation_and_storage(n, end):
    tokens = [new_token() for _ in range(n)]
    assert len(set(tokens)) == n
    for t in tokens:
        assert re.fullmatch(r"[A-Za-z0-9_-]{43,}", t)
        h = hash_token(t)
        assert re.fullmatch(r"[0-9a-f]{64}", h)
        assert registry_key(h) == f"manage:{h}"
    assert expiry_for(end) - end == timedelta(days=90) == MANAGE_TTL

    async def run():
        repos = make_repos()
        tid, bid = ObjectId(), ObjectId()
        tok = await ManageTokens(repos).issue(tid, bid)
        stored = json.dumps(
            [d async for d in repos.registry.query_items(query="SELECT * FROM c")], default=str
        )
        assert tok not in stored
        assert hash_token(tok) in stored

    asyncio.run(run())


# Feature: manage-booking-emails, Property 3: Token resolution round trip
@settings(max_examples=100, deadline=None)
@given(n=st.integers(min_value=1, max_value=5), offset=st.integers(min_value=-1000, max_value=80 * 24 * 60))
def test_property_3_resolution_round_trip(n, offset):
    async def run():
        repos, tid, _s, _p, bid = await _setup()
        mt = ManageTokens(repos)
        tokens = [await mt.issue(tid, bid) for _ in range(n)]
        now = BASE + timedelta(minutes=offset)
        for t in tokens:
            r = await mt.resolve(t, now)
            assert r is not None
            assert r.tenant_id == str(tid)
            assert str(r.booking["_id"]) == str(bid)

    asyncio.run(run())


# Feature: manage-booking-emails, Property 4: Uniform not found and tenant isolation
@settings(max_examples=100, deadline=None)
@given(junk=st.text(max_size=80), after=st.integers(min_value=1, max_value=10_000))
def test_property_4_uniform_not_found(junk, after):
    async def run():
        repos, tid, svc, prov, bid = await _setup()
        mt = ManageTokens(repos)
        # malformed / unknown
        assert await mt.resolve(junk, BASE) is None
        assert await mt.resolve(None, BASE) is None
        assert await mt.resolve(new_token(), BASE) is None
        # valid token: expiry boundary (legacy booking: end + 90 days)
        tok = await mt.issue(tid, bid)
        assert await mt.resolve(tok, BASE + MANAGE_TTL) is not None
        assert await mt.resolve(tok, BASE + MANAGE_TTL + timedelta(seconds=after)) is None
        # mismatched booking id: registry points at a booking that does not exist
        ghost = await mt.issue(tid, ObjectId())
        assert await mt.resolve(ghost, BASE) is None
        # other tenant partition: booking id exists only under another tenant
        other = await seed_tenant(repos, "other")
        cross = await mt.issue(other, bid)
        assert await mt.resolve(cross, BASE) is None
        # deleted token
        await mt.delete(tok)
        assert await mt.resolve(tok, BASE) is None

    asyncio.run(run())


# Feature: manage-booking-emails, Property 4 (stored expiry takes precedence)
@settings(max_examples=100, deadline=None)
@given(delta=st.integers(min_value=-3600, max_value=3600).filter(lambda x: x != 0))
def test_property_4_stored_expiry_boundary(delta):
    async def run():
        exp = BASE + timedelta(days=10)
        repos, tid, _s, _p, bid = await _setup(manage_expires_at=exp)
        mt = ManageTokens(repos)
        tok = await mt.issue(tid, bid)
        assert (await mt.resolve(tok, exp)) is not None
        r = await mt.resolve(tok, exp + timedelta(seconds=delta))
        assert (r is not None) == (delta < 0)

    asyncio.run(run())
