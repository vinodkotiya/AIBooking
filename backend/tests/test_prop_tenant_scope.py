"""Property test for tenant-scoped repository calls.

Feature: deploy-and-onboarding, Property 8: Repository calls are tenant-scoped
**Validates: Requirements 1.7, 8.2**
"""
from __future__ import annotations

import asyncio
import copy

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.tenancy.repository import Cond, TenantScopedRepository
from tests.fakes.fake_container import Fake_Container

SETTINGS = settings(max_examples=100, deadline=None)

A = ObjectId()
B = ObjectId()

_vals = st.integers(min_value=0, max_value=5)
_docs = st.lists(_vals, min_size=0, max_size=6)

_conds = st.lists(
    st.builds(
        Cond,
        st.just("n"),
        st.sampled_from(["=", "!=", "<", "<=", ">", ">="]),
        _vals,
    ),
    max_size=2,
)

# Operations performed as tenant A. Targets: own ids ("own", index) or tenant B's ids ("b", index).
_target = st.tuples(st.sampled_from(["own", "b"]), st.integers(0, 5))
_op = st.one_of(
    st.tuples(st.just("get"), _target),
    st.tuples(st.just("list"), _conds),
    st.tuples(st.just("insert"), _vals, st.booleans(), st.booleans()),
    st.tuples(st.just("update"), _target, _vals),
    st.tuples(st.just("delete"), _target),
)


async def _snapshot(fc: Fake_Container, tenant: ObjectId):
    return sorted(
        [d async for d in fc.query_items("SELECT * FROM c", partition_key=str(tenant))],
        key=lambda d: d["id"],
    )


def _pick(kind, idx, own, b_ids):
    pool = own if kind == "own" else b_ids
    return pool[idx % len(pool)] if pool else ObjectId()


async def _run(b_vals, a_vals, ops, a_kind):
    fc = Fake_Container()
    repo_b = TenantScopedRepository(fc, B, "service")
    repo_a = TenantScopedRepository(fc, A, a_kind)

    b_ids = [await repo_b.insert({"n": v, "name": "b"}) for v in b_vals]
    # Tenant B also owns a provider-kind doc, never visible to a service-kind repo.
    b_ids.append(await TenantScopedRepository(fc, B, "provider").insert({"n": 0}))
    own = [await repo_a.insert({"n": v, "name": "a"}) for v in a_vals]
    b_before = await _snapshot(fc, B)
    fc.calls.clear()

    for op in ops:
        name = op[0]
        if name == "get":
            tid = _pick(*op[1], own, b_ids)
            res = await repo_a.get(tid)
            if tid not in own:
                assert res is None
            else:
                assert res is not None and res["tenant_id"] == A
        elif name == "list":
            res = await repo_a.list(op[1])
            assert all(r["tenant_id"] == A for r in res)
            assert {r["_id"] for r in res} <= set(own)
        elif name == "insert":
            _, n, spoof_ids, spoof_meta = op
            doc = {"n": n}
            if spoof_meta:
                doc["tenant_id"] = B
                doc["kind"] = "bogus"
            if spoof_ids and b_ids[0] not in own:
                doc["_id"] = b_ids[0]
                doc["id"] = str(b_ids[0])
            new_id = await repo_a.insert(doc)
            own.append(new_id)
            stored = await repo_a.get(new_id)
            assert stored is not None
            assert stored["tenant_id"] == A
            if a_kind is not None:  # kind is only enforced by kind-scoped repos
                assert stored.get("kind") == a_kind
        elif name == "update":
            tid = _pick(*op[1], own, b_ids)
            patch = {"n": op[2], "tenant_id": B, "kind": "bogus", "id": str(b_ids[0]), "_id": b_ids[0]}
            ok = await repo_a.update(tid, patch)
            if tid not in own:
                assert ok is False
            else:
                assert ok is True
                after = await repo_a.get(tid)
                assert after["tenant_id"] == A and after["_id"] == tid
                assert after["n"] == op[2]
                if a_kind is not None:
                    assert after.get("kind") == a_kind
        else:  # delete
            tid = _pick(*op[1], own, b_ids)
            ok = await repo_a.delete(tid)
            if tid not in own:
                assert ok is False
            else:
                assert ok is True
                own.remove(tid)

    # Every container call carried tenant A's partition key.
    assert fc.calls
    assert all(pk == str(A) for _, pk in fc.calls), fc.calls
    # Tenant B's data is untouched (items, ETags included).
    assert await _snapshot(fc, B) == b_before


@SETTINGS
@given(
    b_vals=_docs,
    a_vals=_docs,
    ops=st.lists(_op, min_size=1, max_size=12),
    a_kind=st.sampled_from(["service", "provider", None]),
)
def test_repository_calls_are_tenant_scoped(b_vals, a_vals, ops, a_kind):
    asyncio.run(_run(b_vals, a_vals, ops, a_kind))

