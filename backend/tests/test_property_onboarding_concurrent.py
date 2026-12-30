"""Property test for concurrent onboarding.

Feature: self-service-signin, Property 8: Concurrent onboarding for one oid creates one tenant
**Validates: Requirements 7.2, 7.3**
"""
from __future__ import annotations

import asyncio

from hypothesis import given, settings, strategies as st

from app.auth.identity import Identity
from app.tenancy.onboarding import onboard
from tests.fakes_onboarding import _docs, make_onboarding_repos

_OIDS = ["oid-a", "oid-b", "oid-c"]


async def _run(calls: list[str]):
    repos = make_onboarding_repos()
    idents = {o: Identity(oid=o, email=f"{o}@example.com", name=f"Biz {o}") for o in _OIDS}
    results = await asyncio.gather(
        *(onboard(repos, idents[o], None, poll_interval=0.001, poll_timeout=5.0) for o in calls)
    )
    return repos, results


@settings(max_examples=100, deadline=None)
@given(
    target_count=st.integers(min_value=2, max_value=6),
    others=st.lists(st.sampled_from(_OIDS[1:]), max_size=3),
    shuffle_seed=st.randoms(use_true_random=False),
)
def test_concurrent_onboarding_one_tenant_per_oid(target_count, others, shuffle_seed):
    """Feature: self-service-signin, Property 8: Concurrent onboarding for one oid creates one tenant."""
    calls = [_OIDS[0]] * target_count + others
    shuffle_seed.shuffle(calls)
    repos, results = asyncio.run(_run(calls))

    by_oid: dict[str, list] = {}
    for oid, res in zip(calls, results):
        by_oid.setdefault(oid, []).append(res)

    users = list(_docs(repos.users).values())
    tenants = list(_docs(repos.tenants).values())
    assert len(users) == len(by_oid)
    assert len(tenants) == len(by_oid)

    for oid, rs in by_oid.items():
        assert sum(1 for r in rs if r.created) == 1
        assert len({str(r.tenant["_id"]) for r in rs}) == 1
        assert len({str(r.user["_id"]) for r in rs}) == 1
        assert len([u for u in users if u.get("oid") == oid]) == 1
        tid = str(rs[0].tenant["_id"])
        assert len([t for t in tenants if str(t.get("id", t.get("_id"))) == tid]) == 1
        assert all(str(r.user["tenant_id"]) == tid for r in rs)

