"""Property test for Fake_Container partition restriction.

Feature: deploy-and-onboarding, Property 6: Fake_Container partition restriction
**Validates: Requirements 3.4**
"""
from __future__ import annotations

import asyncio

from azure.cosmos.exceptions import CosmosResourceNotFoundError
from hypothesis import given, settings, strategies as st

from tests.fakes.fake_container import Fake_Container

SETTINGS = settings(max_examples=100, deadline=None)

partitions = st.sampled_from(["p0", "p1", "p2", "p3"])
# (partition, id) pairs are unique; ids may repeat across partitions.
item_keys = st.lists(
    st.tuples(partitions, st.sampled_from(["a", "b", "c", "d", "e"])),
    min_size=1, max_size=15, unique=True,
)


async def _collect(it):
    return [x async for x in it]


async def _run(keys, p):
    fc = Fake_Container()
    for part, iid in keys:
        await fc.create_item({"id": iid, "tenant_id": part, "n": 1})

    expected = {(part, iid) for part, iid in keys if part == p}
    got = await _collect(fc.query_items("SELECT * FROM c", partition_key=p))
    assert {(d["tenant_id"], d["id"]) for d in got} == expected

    got_all = await _collect(fc.query_items("SELECT * FROM c", partition_key=None))
    assert {(d["tenant_id"], d["id"]) for d in got_all} == set(keys)
    assert len(got_all) == len(keys)

    # Point reads: own partition succeeds; other partitions 404 unless the id also exists there.
    present = set(keys)
    for part, iid in keys:
        doc = await fc.read_item(iid, part)
        assert doc["tenant_id"] == part and doc["id"] == iid
        for other in ["p0", "p1", "p2", "p3"]:
            if other == part or (other, iid) in present:
                continue
            try:
                await fc.read_item(iid, other)
            except CosmosResourceNotFoundError as e:
                assert e.status_code == 404
            else:
                raise AssertionError(f"read of {iid} under {other} should 404")


@SETTINGS
@given(keys=item_keys, p=partitions)
def test_partition_restriction(keys, p):
    asyncio.run(_run(keys, p))
