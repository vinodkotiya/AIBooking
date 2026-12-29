"""Property test for the Cosmos codec.

Feature: deploy-and-onboarding, Property 10: Codec round trip
**Validates: Requirements 1.1, 8.1**
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.repo.codec import SYSTEM_FIELDS, from_item, to_item

SETTINGS = settings(max_examples=100, deadline=None)

object_ids = st.binary(min_size=12, max_size=12).map(ObjectId)
utc_datetimes = st.datetimes(
    min_value=datetime(1970, 1, 1),
    max_value=datetime(2999, 12, 31),
    timezones=st.just(timezone.utc),
)
prices = st.decimals(min_value=0, max_value=100000, places=2, allow_nan=False, allow_infinity=False)
text = st.text(max_size=20)
# Plain JSON-safe leaves. Keys avoid codec-typed names so nested values stay literal.
json_leaf = st.one_of(
    st.none(), st.booleans(), st.integers(-10**9, 10**9), text,
    st.floats(allow_nan=False, allow_infinity=False, width=32),
)
plain_key = st.text(alphabet="abcdefghxyz", min_size=1, max_size=6)
json_nested = st.recursive(
    json_leaf,
    lambda c: st.one_of(st.lists(c, max_size=3), st.dictionaries(plain_key, c, max_size=3)),
    max_leaves=8,
)
etags = st.uuids().map(lambda u: f'"{u}"')
hhmm = st.times().map(lambda t: t.strftime("%H:%M"))
dates = st.dates().map(lambda d: d.isoformat())


@st.composite
def domain_docs(draw):
    kind = draw(st.sampled_from(["tenant", "user", "service", "booking", "availability", "claim", "registry"]))
    if kind == "tenant":
        tid = draw(object_ids)
        doc = {"_id": tid, "tenant_id": tid, "name": draw(text), "tenant_slug": "acme",
               "timezone": "UTC", "created_at": draw(utc_datetimes)}
    elif kind == "user":
        doc = {"_id": draw(object_ids), "tenant_id": draw(object_ids), "oid": draw(text),
               "email": draw(text), "role": "admin", "created_at": draw(utc_datetimes)}
    elif kind == "service":
        doc = {"_id": draw(object_ids), "tenant_id": draw(object_ids), "kind": "service",
               "name": draw(text), "price": draw(prices), "active": draw(st.booleans()),
               "provider_id": draw(st.one_of(st.none(), object_ids)),
               "tags": draw(st.lists(text, max_size=3)), "meta": draw(json_nested)}
    elif kind == "booking":
        doc = {"_id": draw(object_ids), "tenant_id": draw(object_ids), "service_id": draw(object_ids),
               "resource_id": draw(object_ids), "customer_name": draw(text),
               "customer_phone": draw(st.one_of(st.none(), text)),
               "start_datetime": draw(utc_datetimes), "end_datetime": draw(utc_datetimes),
               "buffer_end_datetime": draw(utc_datetimes), "status": "confirmed",
               "created_at": draw(utc_datetimes), "payment_url": None}
    elif kind == "availability":
        doc = {"_id": draw(object_ids), "tenant_id": draw(object_ids),
               "provider_id": draw(object_ids), "date": draw(dates),
               "windows": draw(st.lists(st.fixed_dictionaries({"start": hhmm, "end": hhmm}), max_size=3))}
    elif kind == "claim":
        rid = draw(object_ids)
        cell = draw(st.integers(0, 10**7))
        doc = {"_id": f"{rid}:{cell}", "tenant_id": draw(object_ids), "resource_id": rid,
               "cell": cell, "booking_id": draw(object_ids), "created_at": draw(utc_datetimes)}
    else:
        key = draw(st.sampled_from(["slug:acme", "oid:0000-1111", "email:" + "a" * 64]))
        doc = {"_id": key, "tenant_id": key, "type": key.split(":")[0],
               "target_tenant_id": draw(object_ids), "user_id": draw(object_ids)}
    return doc


def _wire(item: dict) -> dict:
    return json.loads(json.dumps(item))


@SETTINGS
@given(domain_docs())
def test_round_trip_through_json(doc):
    item = to_item(doc)
    assert "_id" not in item and item["id"] == str(doc["_id"])
    assert from_item(_wire(item)) == doc


@SETTINGS
@given(domain_docs(), etags, st.fixed_dictionaries({}, optional={k: json_leaf for k in SYSTEM_FIELDS}))
def test_etag_and_system_fields(doc, etag, system):
    # Write path strips _etag and system fields, even if present on the input.
    dirty = {**doc, "_etag": etag, **system}
    item = to_item(dirty)
    assert not ({"_etag"} | SYSTEM_FIELDS) & item.keys()
    assert from_item(_wire(item)) == doc
    # Read path keeps _etag, drops system fields.
    read = from_item({**_wire(item), "_etag": etag, **system})
    assert read == {**doc, "_etag": etag}


@SETTINGS
@given(utc_datetimes, utc_datetimes)
def test_datetime_encoding_preserves_order(a, b):
    ea = to_item({"created_at": a})["created_at"]
    eb = to_item({"created_at": b})["created_at"]
    assert (a < b) == (ea < eb)
    assert (a == b) == (ea == eb)


@SETTINGS
@given(st.lists(st.tuples(utc_datetimes, prices), max_size=4), json_nested)
def test_nested_lists_and_dicts(pairs, extra):
    doc = {
        "_id": ObjectId(),
        "tenant_id": ObjectId(),
        "items": [{"created_at": d, "price": p, "resource_id": ObjectId()} for d, p in pairs],
        "extra": {"data": extra},
    }
    assert from_item(_wire(to_item(doc))) == doc
