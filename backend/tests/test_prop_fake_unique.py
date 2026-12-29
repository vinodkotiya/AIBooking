"""Property 7: Fake_Container unique keys are per partition.

Feature: deploy-and-onboarding, Property 7: Fake_Container unique keys are per partition

**Validates: Requirements 3.5**
"""
import asyncio

from azure.cosmos.exceptions import CosmosResourceExistsError
from hypothesis import given, settings, strategies as st

from tests.fakes.fake_container import make_fake_container

# (container name, unique property) pairs taken from CONTAINER_SPECS.
UNIQUE_FIELDS = [("tenants", "tenant_slug"), ("users", "oid"), ("users", "email")]

target = st.sampled_from(UNIQUE_FIELDS)
partition = st.text(alphabet="abcdef", min_size=1, max_size=3)
value = st.text(alphabet="xyz012", min_size=1, max_size=4)
ident = st.text(alphabet="ghijkl", min_size=1, max_size=4)

SETTINGS = settings(max_examples=100, deadline=None)


def _doc(pk: str, id_: str, field: str, val: str, other: str) -> dict:
    # Give every unique field a distinct value so only `field` can collide.
    doc = {"id": id_, "tenant_id": pk}
    for _, f in UNIQUE_FIELDS:
        doc[f] = f"{other}-{f}-{id_}"
    doc[field] = val
    return doc


def _run(coro):
    return asyncio.run(coro)


@SETTINGS
@given(target, partition, value, ident, ident)
def test_same_partition_duplicate_rejected(t, pk, val, id1, id2):
    name, field = t
    if id1 == id2:
        id2 += "z"

    async def go():
        c = make_fake_container(name)
        await c.create_item(_doc(pk, id1, field, val, "a"))
        try:
            await c.create_item(_doc(pk, id2, field, val, "b"))
        except CosmosResourceExistsError as e:
            assert e.status_code == 409
            return
        raise AssertionError("duplicate unique value in same partition was accepted")

    _run(go())


@SETTINGS
@given(target, partition, partition, value, ident, ident)
def test_different_partitions_same_value_accepted(t, pk1, pk2, val, id1, id2):
    name, field = t
    if pk1 == pk2:
        pk2 += "z"

    async def go():
        c = make_fake_container(name)
        await c.create_item(_doc(pk1, id1, field, val, "a"))
        await c.create_item(_doc(pk2, id2, field, val, "b"))
        assert (await c.read_item(id1, pk1))[field] == val
        assert (await c.read_item(id2, pk2))[field] == val

    _run(go())


@SETTINGS
@given(target, partition, value, value, ident, ident)
def test_replace_introducing_duplicate_rejected(t, pk, v1, v2, id1, id2):
    name, field = t
    if id1 == id2:
        id2 += "z"
    if v1 == v2:
        v2 += "q"

    async def go():
        c = make_fake_container(name)
        await c.create_item(_doc(pk, id1, field, v1, "a"))
        second = _doc(pk, id2, field, v2, "b")
        await c.create_item(second)

        # Replace with its own unchanged value is fine.
        await c.replace_item(id2, second)

        # Replace that duplicates the other item's value in the same partition fails.
        dup = dict(second)
        dup[field] = v1
        try:
            await c.replace_item(id2, dup)
        except CosmosResourceExistsError as e:
            assert e.status_code == 409
        else:
            raise AssertionError("replace introducing duplicate was accepted")
        assert (await c.read_item(id2, pk))[field] == v2

        # The same replace is fine when the colliding item lives in another partition.
        other_pk = pk + "z"
        await c.create_item(_doc(other_pk, id2, field, v2, "c"))
        dup_other = dict(_doc(other_pk, id2, field, v1, "c"))
        await c.replace_item(id2, dup_other)
        assert (await c.read_item(id2, other_pk))[field] == v1

    _run(go())


@SETTINGS
@given(
    target,
    st.lists(st.tuples(partition, value), min_size=1, max_size=12),
)
def test_create_accepted_iff_no_same_partition_collision(t, entries):
    """Model check: creation is rejected exactly when (partition, value) was already used."""
    name, field = t

    async def go():
        c = make_fake_container(name)
        seen: set[tuple[str, str]] = set()
        for i, (pk, val) in enumerate(entries):
            doc = _doc(pk, f"id{i}", field, val, "m")
            if (pk, val) in seen:
                try:
                    await c.create_item(doc)
                except CosmosResourceExistsError:
                    continue
                raise AssertionError("expected 409")
            await c.create_item(doc)
            seen.add((pk, val))

    _run(go())
