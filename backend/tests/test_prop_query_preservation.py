"""Preservation: behavior that must be identical before and after the keyword-args fix.

Feature: cosmos-query-keyword-args, Property 2: Preservation

Only keyword calls are made on ``query_items`` (``query`` is the sole positional), so these
tests pass on the unfixed fake and on the fixed keyword-only fake.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**
"""
from __future__ import annotations

import asyncio

from azure.core import MatchConditions
from azure.cosmos.exceptions import (
    CosmosAccessConditionFailedError,
    CosmosResourceExistsError,
    CosmosResourceNotFoundError,
)
from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.tenancy.repository import Cond, TenantScopedRepository
from tests.fakes.fake_container import Fake_Container

SETTINGS = settings(max_examples=50, deadline=None)

_parts = st.sampled_from(["p0", "p1", "p2"])
# unique (partition, id) -> n
_docs = st.dictionaries(
    st.tuples(_parts, st.sampled_from(["a", "b", "c", "d", "e"])),
    st.integers(0, 5),
    min_size=1,
    max_size=12,
)
_oid = st.binary(min_size=12, max_size=12).map(ObjectId)


async def _collect(it):
    return [x async for x in it]


async def _load(docs):
    fc = Fake_Container()
    for (p, i), n in docs.items():
        await fc.create_item({"id": i, "tenant_id": p, "n": n})
    return fc


@SETTINGS
@given(docs=_docs, p=_parts)
def test_partition_scoped_query_returns_only_that_partition(docs, p):
    async def go():
        fc = await _load(docs)
        got = await _collect(fc.query_items("SELECT * FROM c", partition_key=p))
        assert {(d["tenant_id"], d["id"]) for d in got} == {k for k in docs if k[0] == p}

    asyncio.run(go())


@SETTINGS
@given(docs=_docs)
def test_cross_partition_query_none_or_omitted_returns_all(docs):
    async def go():
        fc = await _load(docs)
        for kw in ({"partition_key": None}, {}):
            got = await _collect(fc.query_items("SELECT * FROM c", **kw))
            assert len(got) == len(docs)
            assert {(d["tenant_id"], d["id"]) for d in got} == set(docs)

    asyncio.run(go())


@SETTINGS
@given(
    docs=_docs,
    p=st.one_of(st.none(), _parts),
    threshold=st.integers(0, 5),
    descending=st.booleans(),
)
def test_parameterized_filter_with_order_by(docs, p, threshold, descending):
    async def go():
        fc = await _load(docs)
        direction = "DESC" if descending else "ASC"
        got = await _collect(
            fc.query_items(
                f"SELECT * FROM c WHERE c.n >= @t ORDER BY c.n {direction}",
                parameters=[{"name": "@t", "value": threshold}],
                partition_key=p,
            )
        )
        expected = [n for (kp, _), n in docs.items() if n >= threshold and (p is None or kp == p)]
        assert [d["n"] for d in got] == sorted(expected, reverse=descending)

    asyncio.run(go())


@SETTINGS
@given(
    tenant=_oid,
    other=_oid,
    values=st.lists(st.integers(0, 5), max_size=6),
    other_values=st.lists(st.integers(0, 5), max_size=3),
    threshold=st.integers(0, 5),
    descending=st.booleans(),
)
def test_tenant_scoped_list_is_filtered_ordered_and_isolated(
    tenant, other, values, other_values, threshold, descending
):
    async def go():
        fc = Fake_Container()
        repo = TenantScopedRepository(fc, tenant)
        for v in values:
            await repo.insert({"n": v})
        if other != tenant:
            for v in other_values:
                await TenantScopedRepository(fc, other).insert({"n": v})
        got = await repo.list(
            [Cond("n", ">=", threshold)], order_by=("n", "DESC" if descending else "ASC")
        )
        expected = sorted((v for v in values if v >= threshold), reverse=descending)
        assert [r["n"] for r in got] == expected
        assert all(r["tenant_id"] == tenant for r in got)

    asyncio.run(go())


@SETTINGS
@given(pk=_parts, other_pk=_parts)
def test_crud_error_semantics(pk, other_pk):
    async def go():
        fc = Fake_Container(unique_keys=[["/email"]])
        created = await fc.create_item({"id": "a", "tenant_id": pk, "email": "x@y.io"})

        for coro in (fc.read_item("missing", pk), fc.delete_item("missing", pk)):
            try:
                await coro
            except CosmosResourceNotFoundError as e:
                assert e.status_code == 404
            else:
                raise AssertionError("expected 404")

        for body in ({"id": "a", "tenant_id": pk, "email": "z@y.io"},
                     {"id": "b", "tenant_id": pk, "email": "x@y.io"}):
            try:
                await fc.create_item(body)
            except CosmosResourceExistsError as e:
                assert e.status_code == 409
            else:
                raise AssertionError("expected 409")

        try:
            await fc.replace_item(
                "a", {"id": "a", "tenant_id": pk, "email": "x@y.io"},
                etag='"stale"', match_condition=MatchConditions.IfNotModified,
            )
        except CosmosAccessConditionFailedError as e:
            assert e.status_code == 412
        else:
            raise AssertionError("expected 412")

        ok = await fc.replace_item(
            "a", {"id": "a", "tenant_id": pk, "email": "x@y.io", "v": 1},
            etag=created["_etag"], match_condition=MatchConditions.IfNotModified,
        )
        assert ok["v"] == 1

    asyncio.run(go())


@SETTINGS
@given(docs=_docs, p=st.one_of(st.none(), _parts))
def test_calls_record_query_items_with_partition_key(docs, p):
    async def go():
        fc = await _load(docs)
        before = len(fc.calls)
        await _collect(fc.query_items("SELECT * FROM c", partition_key=p))
        assert fc.calls[before:] == [("query_items", p)]
        await _collect(fc.query_items("SELECT * FROM c"))
        assert fc.calls[-1] == ("query_items", None)

    asyncio.run(go())
