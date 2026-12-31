"""Bug condition exploration: query_items must obey the real azure-cosmos signature rule.

Feature: cosmos-query-keyword-args, Property 1: query_items called with keyword-only extras

The real async SDK implements ``query_items(self, *args, **kwargs)`` and only allows ``query``
positionally (``add_args_to_kwargs(["query"], args, kwargs)``). StrictContainer applies that
exact rule before delegating to the in-memory fake using keywords.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**
"""
from __future__ import annotations

import asyncio
import inspect
import operator

import pytest
from azure.cosmos._utils import add_args_to_kwargs
from azure.cosmos.aio import ContainerProxy
from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo.registry import Registry, email_key, oid_key, slug_key
from app.tenancy.repository import Cond, TenantScopedRepository
from tests.fakes.fake_container import Fake_Container, make_fake_container

SETTINGS = settings(max_examples=50, deadline=None)


class StrictContainer:
    """Wraps a Fake_Container; query_items enforces the real SDK positional-argument rule."""

    def __init__(self, inner: Fake_Container) -> None:
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def query_items(self, *args, **kwargs):
        # Same call the SDK makes; raises ValueError for more than one positional argument.
        add_args_to_kwargs(["query"], args, kwargs)
        return self._inner.query_items(**kwargs)


def test_sdk_query_items_signature_is_var_positional():
    params = inspect.signature(ContainerProxy.query_items).parameters
    assert [p.kind for p in params.values()][1:] == [
        inspect.Parameter.VAR_POSITIONAL,
        inspect.Parameter.VAR_KEYWORD,
    ]


def test_strict_container_rejects_extra_positionals():
    sc = StrictContainer(Fake_Container())
    with pytest.raises(ValueError, match="Expected 1 arguments, but got 2"):
        sc.query_items("SELECT * FROM c", [])


def test_fake_container_rejects_extra_positionals():
    async def go():
        async for _ in Fake_Container().query_items("SELECT * FROM c", [], "pk"):
            pass

    with pytest.raises((ValueError, TypeError)):
        asyncio.run(go())


_OPS = {"=": operator.eq, "!=": operator.ne, "<": operator.lt,
        "<=": operator.le, ">": operator.gt, ">=": operator.ge}
_conds = st.lists(
    st.builds(Cond, st.just("n"), st.sampled_from(sorted(_OPS)), st.integers(0, 5)),
    max_size=3,
)
_oid = st.binary(min_size=12, max_size=12).map(ObjectId)


@SETTINGS
@given(
    tenant=_oid,
    other=_oid,
    values=st.lists(st.integers(0, 5), max_size=6),
    other_values=st.lists(st.integers(0, 5), max_size=3),
    where=_conds,
    descending=st.booleans(),
)
def test_repository_list_accepted_by_strict_container(
    tenant, other, values, other_values, where, descending
):
    async def go():
        sc = StrictContainer(Fake_Container())
        repo = TenantScopedRepository(sc, tenant)
        for v in values:
            await repo.insert({"n": v})
        if other != tenant:
            for v in other_values:
                await TenantScopedRepository(sc, other).insert({"n": v})
        got = await repo.list(where, order_by=("n", "DESC" if descending else "ASC"))
        expected = [v for v in values if all(_OPS[c.op](v, c.value) for c in where)]
        assert sorted(r["n"] for r in got) == sorted(expected)
        assert all(r["tenant_id"] == tenant for r in got)

    asyncio.run(go())


def test_reset_legacy_accepted_by_strict_container():
    from app.db import CONTAINER_NAMES, Repositories
    from scripts.reset_legacy import reset_all

    async def go():
        repos = Repositories(
            **{n: StrictContainer(make_fake_container(n)) for n in CONTAINER_NAMES}
        )
        tid = str(ObjectId())
        await repos.tenants.create_item({"id": tid, "tenant_id": tid, "tenant_slug": "a", "name": "A"})
        bid = str(ObjectId())
        await repos.bookings.create_item({"id": bid, "tenant_id": tid})
        await repos.slot_claims.create_item({"id": "c:1", "tenant_id": tid, "booking_id": bid})
        reports = await reset_all(repos, confirm=True)
        assert reports[0].errors == 0 and reports[0].deleted["bookings"] == 1
        assert reports[0].claims_deleted == 1 and reports[0].provider_created

    asyncio.run(go())


def test_reset_legacy_query_items_calls_use_keywords():
    import ast
    import pathlib

    import scripts.reset_legacy as mod

    tree = ast.parse(pathlib.Path(mod.__file__).read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "query_items"]
    assert calls
    for c in calls:
        assert not c.args and "query" in {k.arg for k in c.keywords}


@SETTINGS
@given(
    slugs=st.lists(st.sampled_from(["a", "b", "acme", "x1"]), max_size=4, unique=True),
    n_users=st.integers(0, 3),
)
def test_registry_reindex_accepted_by_strict_container(slugs, n_users):
    async def go():
        registry = StrictContainer(make_fake_container("registry"))
        tenants = StrictContainer(make_fake_container("tenants"))
        users = StrictContainer(make_fake_container("users"))
        tids = []
        for s in slugs:
            tid = str(ObjectId())
            tids.append(tid)
            await tenants.create_item({"id": tid, "tenant_id": tid, "tenant_slug": s})
        expected = {slug_key(s) for s in slugs}
        for i in range(n_users):
            if not tids:
                break
            tid = tids[i % len(tids)]
            await users.create_item(
                {"id": f"u{i}", "tenant_id": tid, "oid": f"o{i}", "email": f"u{i}@x.io"}
            )
            expected |= {oid_key(f"o{i}"), email_key(f"u{i}@x.io")}

        await Registry(registry, tenants, users).reindex()

        ids = {d["id"] async for d in registry.query_items("SELECT * FROM c")}
        assert ids == expected

    asyncio.run(go())
