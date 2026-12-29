"""Property 9: Registry uniqueness and lookup.

Feature: deploy-and-onboarding, Property 9: Registry uniqueness and lookup

**Validates: Requirements 1.3, 1.4**
"""
import asyncio
from types import SimpleNamespace

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo.registry import Registry
from app.tenancy.provisioning import SlugTaken, UserExists, create_tenant, create_user
from tests.fakes.fake_container import make_fake_container

SETTINGS = settings(max_examples=100, deadline=None)

SLUGS = ["a", "b", "acme", "acme-2", "x1"]
OIDS = ["o1", "o2", "o3"]
EMAILS = ["a@b.c", "d@e.f", "g@h.i"]
INVALID_SLUGS = ["Acme", "a/b", "-a", "a--b", "", "a b", "a?b", "a#b", "A"]


def _variant(base: str, mask: list[bool], pad: tuple[int, int]) -> str:
    chars = [c.upper() if m else c for c, m in zip(base, mask + [False] * len(base))]
    return " " * pad[0] + "".join(chars) + " " * pad[1]


tenant_op = st.tuples(st.just("tenant"), st.sampled_from(SLUGS), st.booleans())
user_op = st.tuples(
    st.just("user"),
    st.integers(0, 5),
    st.sampled_from(EMAILS),
    st.lists(st.booleans(), min_size=5, max_size=5),
    st.tuples(st.integers(0, 2), st.integers(0, 2)),
    st.one_of(st.none(), st.sampled_from(OIDS)),
    st.booleans(),
)
ops_strategy = st.lists(st.one_of(tenant_op, user_op), min_size=1, max_size=25)


def _make():
    repos = SimpleNamespace(
        registry=make_fake_container("registry"),
        tenants=make_fake_container("tenants"),
        users=make_fake_container("users"),
    )
    return repos, Registry(repos.registry, repos.tenants, repos.users)


async def _registry_ids(repos) -> set[str]:
    return {d["id"] async for d in repos.registry.query_items("SELECT * FROM c", None, None)}


async def _check(repos, reg, slugs, oids, emails):
    """Every lookup returns the created doc; registry holds exactly the model's claims."""
    for slug in SLUGS:
        found = await reg.find_tenant_by_slug(slug)
        if slug in slugs:
            assert found is not None and found["_id"] == slugs[slug]
            assert found["tenant_slug"] == slug
        else:
            assert found is None
    for oid in OIDS:
        found = await reg.find_user("oid", oid)
        if oid in oids:
            assert found is not None and found["_id"] == oids[oid]
        else:
            assert found is None
    for email in EMAILS:
        found = await reg.find_user("email", email)
        if email in emails:
            assert found is not None and found["_id"] == emails[email]
            assert found["email"] == email
        else:
            assert found is None
    assert len(await _registry_ids(repos)) == len(slugs) + len(oids) + len(emails)


@SETTINGS
@given(ops_strategy)
def test_registry_uniqueness_and_lookup(ops):
    async def go():
        repos, reg = _make()
        slugs: dict[str, ObjectId] = {}
        oids: dict[str, ObjectId] = {}
        emails: dict[str, ObjectId] = {}
        tenant_ids: list[ObjectId] = []

        for op in ops:
            if op[0] == "tenant":
                _, slug, fail = op
                t = {"_id": ObjectId(), "name": "T", "tenant_slug": slug, "timezone": "UTC"}
                if slug in slugs:
                    try:
                        await create_tenant(repos, t)
                    except SlugTaken:
                        pass
                    else:
                        raise AssertionError("duplicate slug accepted")
                elif fail:
                    repos.tenants.fail_on("create_item", 1, RuntimeError("boom"))
                    try:
                        await create_tenant(repos, t)
                    except RuntimeError:
                        pass
                    else:
                        raise AssertionError("injected failure not raised")
                else:
                    tid = await create_tenant(repos, t)
                    assert tid == t["_id"]
                    slugs[slug] = tid
                    tenant_ids.append(tid)
            else:
                _, tidx, base, mask, pad, oid, fail = op
                if not tenant_ids:
                    continue
                tid = tenant_ids[tidx % len(tenant_ids)]
                email = _variant(base, mask, pad)
                u = {"_id": ObjectId(), "tenant_id": tid, "email": email, "oid": oid, "role": "admin"}
                conflict = base in emails or (oid is not None and oid in oids)
                if conflict:
                    try:
                        await create_user(repos, u)
                    except UserExists:
                        pass
                    else:
                        raise AssertionError("duplicate oid/email accepted")
                elif fail:
                    repos.users.fail_on("create_item", 1, RuntimeError("boom"))
                    try:
                        await create_user(repos, u)
                    except RuntimeError:
                        pass
                    else:
                        raise AssertionError("injected failure not raised")
                else:
                    uid = await create_user(repos, u)
                    assert uid == u["_id"]
                    emails[base] = uid
                    if oid is not None:
                        oids[oid] = uid
            # Existing lookups are intact and failed creates left no claims behind.
            await _check(repos, reg, slugs, oids, emails)

    asyncio.run(go())


@SETTINGS
@given(
    st.sampled_from(SLUGS),
    st.sampled_from(EMAILS),
    st.lists(st.booleans(), min_size=5, max_size=5),
    st.tuples(st.integers(0, 2), st.integers(0, 2)),
    st.lists(st.booleans(), min_size=5, max_size=5),
    st.tuples(st.integers(0, 2), st.integers(0, 2)),
)
def test_email_lookup_and_conflict_ignore_case_and_whitespace(slug, base, m1, p1, m2, p2):
    async def go():
        repos, reg = _make()
        tid = await create_tenant(repos, {"_id": ObjectId(), "name": "T", "tenant_slug": slug})
        other = await create_tenant(
            repos, {"_id": ObjectId(), "name": "T2", "tenant_slug": slug + "-other"}
        )
        uid = await create_user(
            repos, {"_id": ObjectId(), "tenant_id": tid, "email": _variant(base, m1, p1)}
        )
        # Any other spelling finds the same user and conflicts, also from another tenant.
        assert (await reg.find_user("email", _variant(base, m2, p2)))["_id"] == uid
        for target in (tid, other):
            try:
                await create_user(
                    repos,
                    {"_id": ObjectId(), "tenant_id": target, "email": _variant(base, m2, p2)},
                )
            except UserExists:
                pass
            else:
                raise AssertionError("duplicate email accepted")

    asyncio.run(go())


@SETTINGS
@given(st.sampled_from(INVALID_SLUGS), st.sampled_from(SLUGS))
def test_invalid_slug_lookup_makes_no_cosmos_call(bad, good):
    async def go():
        repos, reg = _make()
        await create_tenant(repos, {"_id": ObjectId(), "name": "T", "tenant_slug": good})
        before = (list(repos.registry.calls), list(repos.tenants.calls))
        assert await reg.find_tenant_by_slug(bad) is None
        assert (repos.registry.calls, repos.tenants.calls) == before

    asyncio.run(go())
