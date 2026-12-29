from types import SimpleNamespace

import pytest
from bson import ObjectId

from app.repo.registry import Registry, email_key
from app.tenancy.provisioning import SlugTaken, UserExists, create_tenant, create_user
from tests.fakes.fake_container import make_fake_container


def make():
    repos = SimpleNamespace(
        registry=make_fake_container("registry"),
        tenants=make_fake_container("tenants"),
        users=make_fake_container("users"),
    )
    return repos, Registry(repos.registry, repos.tenants, repos.users)


def tenant(slug):
    return {"_id": ObjectId(), "name": "T", "tenant_slug": slug, "timezone": "UTC"}


def user(tid, email, oid=None):
    return {"_id": ObjectId(), "tenant_id": tid, "email": email, "oid": oid, "role": "admin"}


@pytest.mark.asyncio
async def test_slug_lookup_and_uniqueness():
    repos, reg = make()
    t = tenant("acme")
    tid = await create_tenant(repos, t)
    found = await reg.find_tenant_by_slug("acme")
    assert found["_id"] == tid and found["tenant_slug"] == "acme"
    with pytest.raises(SlugTaken):
        await create_tenant(repos, tenant("acme"))
    assert await reg.find_tenant_by_slug("nope") is None


@pytest.mark.asyncio
async def test_invalid_slug_makes_no_cosmos_call():
    repos, reg = make()
    for bad in ("Acme", "a/b", "-a", "a--b", ""):
        assert await reg.find_tenant_by_slug(bad) is None
    assert repos.registry.calls == [] and repos.tenants.calls == []


@pytest.mark.asyncio
async def test_tenant_compensation_on_failure():
    repos, _ = make()
    repos.tenants.fail_on("create_item", 1, RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        await create_tenant(repos, tenant("acme"))
    await create_tenant(repos, tenant("acme"))  # claim was released


@pytest.mark.asyncio
async def test_user_lookup_by_oid_and_email_and_conflicts():
    repos, reg = make()
    tid = await create_tenant(repos, tenant("acme"))
    u = user(tid, "  A@B.C ", "oid-1")
    uid = await create_user(repos, u)
    assert (await reg.find_user("oid", "oid-1"))["_id"] == uid
    assert (await reg.find_user("email", "a@b.c"))["_id"] == uid
    assert (await reg.find_user("email", " A@b.C "))["_id"] == uid
    with pytest.raises(UserExists):
        await create_user(repos, user(tid, "a@b.c", "oid-2"))
    with pytest.raises(UserExists):
        await create_user(repos, user(tid, "x@b.c", "oid-1"))
    # rejected call left no claim behind
    assert await reg.find_user("email", "x@b.c") is None
    assert await reg.find_user("oid", "oid-2") is None


@pytest.mark.asyncio
async def test_users_without_oid_use_sentinel_and_no_claim():
    repos, reg = make()
    tid = await create_tenant(repos, tenant("acme"))
    u1 = await create_user(repos, user(tid, "a@b.c"))
    u2 = await create_user(repos, user(tid, "d@e.f"))
    stored = await repos.users.read_item(str(u1), str(tid))
    assert stored["oid"] == f"unset-{u1}"
    assert await reg.find_user("oid", stored["oid"]) is None
    assert (await reg.find_user("email", "d@e.f"))["_id"] == u2


@pytest.mark.asyncio
async def test_user_compensation_on_failure():
    repos, reg = make()
    tid = await create_tenant(repos, tenant("acme"))
    repos.users.fail_on("create_item", 1, RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        await create_user(repos, user(tid, "a@b.c", "oid-1"))
    assert await reg.find_user("oid", "oid-1") is None
    assert await reg.find_user("email", "a@b.c") is None
    await create_user(repos, user(tid, "a@b.c", "oid-1"))


@pytest.mark.asyncio
async def test_reindex_recreates_missing_and_is_idempotent():
    repos, reg = make()
    tid = await create_tenant(repos, tenant("acme"))
    uid = await create_user(repos, user(tid, "a@b.c", "oid-1"))
    await repos.registry.delete_item("slug:acme", "slug:acme")
    await repos.registry.delete_item(email_key("a@b.c"), email_key("a@b.c"))
    await reg.reindex()
    await reg.reindex()
    assert (await reg.find_tenant_by_slug("acme"))["_id"] == tid
    assert (await reg.find_user("email", "a@b.c"))["_id"] == uid
    assert (await reg.find_user("oid", "oid-1"))["_id"] == uid
