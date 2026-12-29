from datetime import datetime, timezone

import pytest
from azure.cosmos.exceptions import CosmosAccessConditionFailedError
from bson import ObjectId

from app.tenancy.repository import Cond, TenantScopedRepository
from tests.fakes.fake_container import make_fake_container


def make(kind=None, tenant=None, container=None):
    c = container or make_fake_container("services")
    return c, TenantScopedRepository(c, tenant or ObjectId(), kind)


async def test_insert_get_roundtrip_and_override():
    c, repo = make("service")
    other = ObjectId()
    when = datetime(2025, 3, 4, 10, tzinfo=timezone.utc)
    oid = await repo.insert({"tenant_id": other, "kind": "provider", "name": "A", "created_at": when})
    doc = await repo.get(oid)
    assert doc["_id"] == oid and doc["tenant_id"] == repo.tenant_id
    assert doc["kind"] == "service" and doc["created_at"] == when and "_etag" in doc
    assert all(pk == str(repo.tenant_id) for _, pk in c.calls)


async def test_kind_mismatch_and_isolation():
    c, svc = make("service")
    prov = TenantScopedRepository(c, svc.tenant_id, "provider")
    oid = await svc.insert({"name": "S"})
    assert await prov.get(oid) is None
    assert await prov.delete(oid) is False
    stranger = TenantScopedRepository(c, ObjectId(), "service")
    assert await stranger.get(oid) is None


async def test_list_where_order_and_in():
    _, repo = make()
    ids = [await repo.insert({"n": n, "active": n % 2 == 0}) for n in (1, 2, 3, 4)]
    rows = await repo.list([Cond("active", "=", True)], order_by=("n", "DESC"))
    assert [r["n"] for r in rows] == [4, 2]
    rows = await repo.list([Cond("_id", "IN", ids[:2])], order_by=("n", "ASC"))
    assert [r["n"] for r in rows] == [1, 2]
    with pytest.raises(ValueError):
        await repo.list([Cond("n; DROP", "=", 1)])


async def test_update_merges_and_ignores_protected():
    _, repo = make("service")
    oid = await repo.insert({"name": "S", "price": 1})
    assert await repo.update(oid, {"name": "T", "tenant_id": ObjectId(), "kind": "x"}) is True
    doc = await repo.get(oid)
    assert doc["name"] == "T" and doc["price"] == 1
    assert doc["tenant_id"] == repo.tenant_id and doc["kind"] == "service"
    assert await repo.update(ObjectId(), {"name": "z"}) is False


async def test_update_retries_on_412_then_raises():
    c, repo = make()
    oid = await repo.insert({"name": "S"})
    err = lambda: CosmosAccessConditionFailedError(status_code=412, message="x")
    c.fail_on("replace_item", 1, err())
    assert await repo.update(oid, {"name": "T"}) is True
    for n in (1, 2, 3):
        c.fail_on("replace_item", n, err())
    with pytest.raises(CosmosAccessConditionFailedError):
        await repo.update(oid, {"name": "U"})


async def test_delete():
    _, repo = make()
    oid = await repo.insert({"name": "S"})
    assert await repo.delete(oid) is True
    assert await repo.delete(oid) is False
    assert await repo.get(oid) is None
