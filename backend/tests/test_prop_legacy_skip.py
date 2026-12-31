"""Property 20: Legacy documents are skipped.

Feature: provider-services-pricing, Property 20: Legacy documents are skipped

**Validates: Requirements 15.1, 15.2**

Tested at the repository layer: the admin/public routers are rewritten in tasks 5.x/6.x,
and the endpoint-level check (legacy docs never appear in responses or cause 5xx) is
covered once those routers exist.
"""
import asyncio

from bson import ObjectId
from hypothesis import given, strategies as st
from pydantic import BaseModel

from app.tenancy.repository import parse_or_skip
from tests.conftest import make_repos

_KEYS = st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=8).filter(
    lambda k: k not in ("id", "_id", "tenant_id", "kind", "_etag", "schema_version")
)
_VALUES = st.one_of(st.none(), st.booleans(), st.integers(-5, 5), st.text(max_size=8),
                    st.lists(st.integers(0, 3), max_size=3))
_SHAPE = st.dictionaries(_KEYS, _VALUES, max_size=4)
# Anything that is not the integer 2 (floats excluded: 2.0 == 2 in Python).
_LEGACY_VERSION = st.one_of(
    st.just(None), st.integers(-3, 10).filter(lambda v: v != 2), st.text(max_size=3), st.booleans()
)

_CONTAINERS = st.sampled_from(["services", "availability", "bookings"])
_KINDS = st.sampled_from(["service", "provider"])
# Each entry: (is_current, schema_version when present or MISSING, extra shape, kind)
_ENTRY = st.tuples(st.booleans(), st.one_of(st.none(), _LEGACY_VERSION), _SHAPE, _KINDS)


class _Strict(BaseModel):
    name: str
    price: int


class _FromDoc:
    @classmethod
    def from_document(cls, doc):
        return doc["required"]  # KeyError on arbitrary shapes


async def _run(name, tid, other_tid, entries):
    repos = make_repos()
    raw = repos.scoped(name, tid, current_only=False)
    other_raw = repos.scoped(name, other_tid, current_only=False)
    current_ids, legacy_ids = set(), set()
    for i, (is_current, version, shape, kind) in enumerate(entries):
        doc = dict(shape)
        if name == "services":
            doc["kind"] = kind
        if is_current:
            doc["schema_version"] = 2
        elif i % 2 == 0 and version is not None:
            doc["schema_version"] = version
        # else: schema_version missing entirely
        doc_id = await raw.insert(doc)
        (current_ids if is_current else legacy_ids).add(doc_id)
    # Another tenant's current doc must never leak in.
    await other_raw.insert({"schema_version": 2, **({"kind": "service"} if name == "services" else {})})

    kinds = ["service", "provider"] if name == "services" else [None]
    for kind in kinds:
        repo = repos.scoped(name, tid, kind) if kind else repos.scoped(name, tid)
        listed = await repo.list()
        expected = {
            d_id for d_id in current_ids
            if kind is None or (await raw.get(d_id))["kind"] == kind
        }
        assert {d["_id"] for d in listed} == expected
        assert all(d["schema_version"] == 2 for d in listed)
        for lid in legacy_ids:
            assert await repo.get(lid) is None
        for cid in expected:
            assert (await repo.get(cid)) is not None


@given(_CONTAINERS, st.lists(_ENTRY, max_size=10))
def test_legacy_documents_are_skipped(name, entries):
    """Feature: provider-services-pricing, Property 20: Legacy documents are skipped"""
    asyncio.run(_run(name, ObjectId(), ObjectId(), entries))


@given(st.dictionaries(st.text(max_size=6), _VALUES, max_size=5))
def test_parse_or_skip_never_raises(doc):
    """Feature: provider-services-pricing, Property 20: Legacy documents are skipped"""
    result = parse_or_skip(_Strict, doc)
    assert result is None or isinstance(result, _Strict)
    assert parse_or_skip(_FromDoc, doc) is None or "required" in doc
