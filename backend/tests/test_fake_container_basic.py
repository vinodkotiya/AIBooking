import pytest
from azure.core import MatchConditions
from azure.cosmos.exceptions import (
    CosmosAccessConditionFailedError,
    CosmosResourceExistsError,
    CosmosResourceNotFoundError,
)

from app.repo.specs import CONTAINER_SPECS
from tests.fakes.fake_container import make_fake_container


async def _all(it):
    return [x async for x in it]


@pytest.mark.asyncio
async def test_create_read_conflict_and_partition_isolation():
    c = make_fake_container(CONTAINER_SPECS["services"])
    created = await c.create_item({"id": "a", "tenant_id": "t1", "n": 1})
    assert created["_etag"] and "_ts" in created
    with pytest.raises(CosmosResourceExistsError):
        await c.create_item({"id": "a", "tenant_id": "t1"})
    await c.create_item({"id": "a", "tenant_id": "t2"})
    with pytest.raises(CosmosResourceNotFoundError):
        await c.read_item("a", "t3")


@pytest.mark.asyncio
async def test_etag_preconditions():
    c = make_fake_container("bookings")
    doc = await c.create_item({"id": "b", "tenant_id": "t"})
    new = await c.replace_item("b", {**doc, "x": 1}, etag=doc["_etag"], match_condition=MatchConditions.IfNotModified)
    assert new["_etag"] != doc["_etag"]
    with pytest.raises(CosmosAccessConditionFailedError):
        await c.replace_item("b", doc, etag=doc["_etag"], match_condition=MatchConditions.IfNotModified)
    with pytest.raises(CosmosAccessConditionFailedError):
        await c.delete_item("b", "t", etag=doc["_etag"], match_condition=MatchConditions.IfNotModified)
    await c.delete_item("b", "t", etag=new["_etag"], match_condition=MatchConditions.IfNotModified)


@pytest.mark.asyncio
async def test_unique_key_per_partition():
    c = make_fake_container("tenants")
    await c.create_item({"id": "1", "tenant_id": "t1", "tenant_slug": "s"})
    await c.create_item({"id": "2", "tenant_id": "t2", "tenant_slug": "s"})
    with pytest.raises(CosmosResourceExistsError):
        await c.create_item({"id": "3", "tenant_id": "t1", "tenant_slug": "s"})


@pytest.mark.asyncio
async def test_query_grammar_and_scope():
    c = make_fake_container("bookings")
    for i, (t, s) in enumerate([("t1", "confirmed"), ("t1", "cancelled"), ("t2", "confirmed")]):
        await c.create_item({"id": str(i), "tenant_id": t, "status": s, "n": i})
    q = "SELECT * FROM c WHERE c.status IN (@p0, @p1) AND c.n >= @p2 ORDER BY c.n DESC"
    params = [{"name": "@p0", "value": "confirmed"}, {"name": "@p1", "value": "pending"}, {"name": "@p2", "value": 0}]
    assert [d["id"] for d in await _all(c.query_items(q, parameters=params, partition_key="t1"))] == ["0"]
    assert [d["id"] for d in await _all(c.query_items(q, parameters=params))] == ["2", "0"]
    with pytest.raises(NotImplementedError):
        await _all(c.query_items("SELECT c.id FROM c"))
    assert ("query_items", "t1") in c.calls


@pytest.mark.asyncio
async def test_fail_on_and_copies():
    c = make_fake_container("bookings")
    c.fail_on("create_item", 2, RuntimeError("boom"))
    d = await c.create_item({"id": "1", "tenant_id": "t"})
    with pytest.raises(RuntimeError):
        await c.create_item({"id": "2", "tenant_id": "t"})
    d["mut"] = True
    assert "mut" not in await c.read_item("1", "t")
