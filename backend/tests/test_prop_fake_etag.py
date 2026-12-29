"""Feature: deploy-and-onboarding, Property 5: Fake_Container create conflicts and ETag preconditions

**Validates: Requirements 3.2, 3.3**
"""
from __future__ import annotations

import asyncio

import pytest
from azure.core import MatchConditions
from azure.cosmos.exceptions import (
    CosmosAccessConditionFailedError,
    CosmosResourceExistsError,
    CosmosResourceNotFoundError,
)
from hypothesis import given, settings, strategies as st

from tests.fakes.fake_container import Fake_Container

PKS = st.sampled_from(["p1", "p2", "p3"])
IDS = st.sampled_from(["a", "b", "c"])
OPS = st.lists(
    st.tuples(
        st.sampled_from(
            ["create", "replace_fresh", "replace_stale", "delete_fresh", "delete_stale"]
        ),
        PKS,
        IDS,
        st.integers(0, 100),
    ),
    min_size=1,
    max_size=40,
)


async def _run(ops) -> None:
    c = Fake_Container("/tenant_id")
    model: dict[tuple[str, str], dict] = {}  # (pk, id) -> stored item
    history: dict[tuple[str, str], list[str]] = {}  # all etags ever seen

    for op, pk, id_, val in ops:
        key = (pk, id_)
        exists = key in model

        if op == "create":
            body = {"id": id_, "tenant_id": pk, "v": val}
            if exists:
                with pytest.raises(CosmosResourceExistsError) as ei:
                    await c.create_item(body)
                assert ei.value.status_code == 409
            else:
                created = await c.create_item(body)
                model[key] = created
                history.setdefault(key, []).append(created["_etag"])
            assert (await c.read_item(id_, pk))["_etag"] == model[key]["_etag"]
            continue

        body = {"id": id_, "tenant_id": pk, "v": val}
        if not exists:
            fn = (
                c.replace_item(id_, body, etag='"x"', match_condition=MatchConditions.IfNotModified)
                if op.startswith("replace")
                else c.delete_item(id_, pk, etag='"x"', match_condition=MatchConditions.IfNotModified)
            )
            with pytest.raises(CosmosResourceNotFoundError):
                await fn
            continue

        current = model[key]["_etag"]
        stale_candidates = [e for e in history[key] if e != current] or ['"never-valid"']
        if op.endswith("stale"):
            stale = stale_candidates[val % len(stale_candidates)]
            if op.startswith("replace"):
                coro = c.replace_item(
                    id_, body, etag=stale, match_condition=MatchConditions.IfNotModified
                )
            else:
                coro = c.delete_item(
                    id_, pk, etag=stale, match_condition=MatchConditions.IfNotModified
                )
            with pytest.raises(CosmosAccessConditionFailedError) as ei:
                await coro
            assert ei.value.status_code == 412
            # stored item unchanged
            after = await c.read_item(id_, pk)
            assert after == model[key]
        elif op == "replace_fresh":
            new = await c.replace_item(
                id_, body, etag=current, match_condition=MatchConditions.IfNotModified
            )
            assert new["_etag"] != current
            assert new["v"] == val
            model[key] = new
            history[key].append(new["_etag"])
            assert await c.read_item(id_, pk) == new
        else:  # delete_fresh
            await c.delete_item(
                id_, pk, etag=current, match_condition=MatchConditions.IfNotModified
            )
            del model[key]
            with pytest.raises(CosmosResourceNotFoundError):
                await c.read_item(id_, pk)


@settings(max_examples=100, deadline=None)
@given(ops=OPS)
def test_create_conflicts_and_etag_preconditions(ops):
    asyncio.run(_run(ops))


@settings(max_examples=100, deadline=None)
@given(id_=IDS, pk1=PKS, pk2=PKS)
def test_same_id_in_other_partition_is_not_a_conflict(id_, pk1, pk2):
    async def go():
        c = Fake_Container("/tenant_id")
        await c.create_item({"id": id_, "tenant_id": pk1})
        if pk1 == pk2:
            with pytest.raises(CosmosResourceExistsError):
                await c.create_item({"id": id_, "tenant_id": pk2})
        else:
            await c.create_item({"id": id_, "tenant_id": pk2})

    asyncio.run(go())
