"""Property test for scripts.reset_legacy.

Feature: provider-services-pricing, Property 21: Reset_Script behavior
**Validates: Requirements 15.3, 15.4, 15.5, 15.6, 15.7**
"""
from __future__ import annotations

import asyncio
import copy

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo.claims import claim_id
from scripts.reset_legacy import COLLECTIONS, reset_all
from tests.conftest import make_repos

ALL = COLLECTIONS + ("slot_claims",)

# per tenant: (has_provider, n_legacy/n_current per collection, legacy claims, current claims)
tenant_st = st.fixed_dictionaries(
    {
        "provider": st.booleans(),
        "legacy": st.fixed_dictionaries({c: st.integers(0, 3) for c in COLLECTIONS}),
        "current": st.fixed_dictionaries({c: st.integers(0, 3) for c in COLLECTIONS}),
        "legacy_claims": st.integers(0, 3),
        "current_claims": st.integers(0, 2),
    }
)


async def _seed(repos, specs):
    expected = {}
    for spec in specs:
        tid = ObjectId()
        pk = str(tid)
        await repos.tenants.create_item(
            {"id": pk, "tenant_id": pk, "name": "T", "tenant_slug": f"s{pk}"}
        )
        legacy_bookings = []
        current_bookings = []
        for c in COLLECTIONS:
            for _ in range(spec["legacy"][c]):
                did = str(ObjectId())
                await getattr(repos, c).create_item({"id": did, "tenant_id": pk, "n": 1})
                if c == "bookings":
                    legacy_bookings.append(did)
            for _ in range(spec["current"][c]):
                did = str(ObjectId())
                await getattr(repos, c).create_item(
                    {"id": did, "tenant_id": pk, "n": 2, "schema_version": 2}
                )
                if c == "bookings":
                    current_bookings.append(did)
        if spec["provider"]:
            await repos.services.create_item(
                {"id": str(ObjectId()), "tenant_id": pk, "kind": "provider",
                 "name": "P", "schema_version": 2}
            )
        n_lc = spec["legacy_claims"] if legacy_bookings else 0
        for i in range(n_lc):
            await repos.slot_claims.create_item(
                {"id": claim_id(ObjectId(), i), "tenant_id": pk,
                 "booking_id": legacy_bookings[i % len(legacy_bookings)]}
            )
        n_cc = spec["current_claims"] if current_bookings else 0
        for i in range(n_cc):
            await repos.slot_claims.create_item(
                {"id": claim_id(ObjectId(), i), "tenant_id": pk,
                 "booking_id": current_bookings[i % len(current_bookings)]}
            )
        expected[pk] = {"legacy": dict(spec["legacy"]), "claims": n_lc,
                        "had_provider": spec["provider"]}
    return expected


def _snapshot(repos):
    return {n: copy.deepcopy(getattr(repos, n)._data) for n in ALL}


def _docs(repos, name):
    return {pk: dict(items) for pk, items in getattr(repos, name)._data.items()}


@settings(max_examples=100, deadline=None)
@given(specs=st.lists(tenant_st, min_size=1, max_size=4))
def test_property_21_reset_script_behavior(specs):
    """Feature: provider-services-pricing, Property 21: Reset_Script behavior"""

    async def scenario():
        repos = make_repos()
        expected = await _seed(repos, specs)
        before = _snapshot(repos)

        # dry run: nothing changes, counts reported
        dry = await reset_all(repos, confirm=False)
        assert _snapshot(repos) == before
        assert {r.tenant_id for r in dry} == set(expected)
        for r in dry:
            e = expected[r.tenant_id]
            assert r.legacy == e["legacy"]
            assert r.claims_found == e["claims"]
            assert r.would_create_provider == (not e["had_provider"])
            assert not r.provider_created and r.errors == 0
            assert r.deleted == {c: 0 for c in COLLECTIONS}

        # confirmed run
        run = await reset_all(repos, confirm=True)
        for r in run:
            e = expected[r.tenant_id]
            assert r.deleted == e["legacy"]
            assert r.claims_deleted == e["claims"]
            assert r.provider_created == (not e["had_provider"])
            assert r.errors == 0
        after = _snapshot(repos)
        for c in COLLECTIONS:
            for pk, items in after[c].items():
                for did, doc in items.items():
                    assert doc.get("schema_version") == 2 or doc.get("kind") == "provider"
        # every new-shape doc unchanged
        for c in COLLECTIONS:
            for pk, items in before[c].items():
                for did, doc in items.items():
                    if doc.get("schema_version") == 2:
                        assert after[c][pk][did] == doc
        # surviving claims all belong to surviving bookings, unchanged
        for pk, items in before["slot_claims"].items():
            for cid, doc in items.items():
                if doc["booking_id"] in after["bookings"].get(pk, {}):
                    assert after["slot_claims"][pk][cid] == doc
                else:
                    assert cid not in after["slot_claims"].get(pk, {})
        # every tenant has >= 1 provider
        for pk in expected:
            provs = [d for d in after["services"].get(pk, {}).values()
                     if d.get("kind") == "provider"]
            assert len(provs) >= 1

        # second confirmed run is a no-op
        again = await reset_all(repos, confirm=True)
        assert _snapshot(repos) == after
        for r in again:
            assert r.deleted == {c: 0 for c in COLLECTIONS}
            assert r.claims_deleted == 0 and not r.provider_created and r.errors == 0

    asyncio.run(scenario())
