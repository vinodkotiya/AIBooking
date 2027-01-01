"""Codec between domain documents (ObjectId/datetime/Decimal) and Cosmos JSON items.

``to_item`` and ``from_item`` are inverse on every document the models produce.
Decoding is driven by explicit field-name sets because JSON strings carry no type.
"""
from __future__ import annotations

from datetime import date, datetime, time, timezone
from decimal import Decimal
from typing import Any

from bson import ObjectId

DATETIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"

OBJECT_ID_FIELDS = frozenset(
    {
        "tenant_id",
        "service_id",
        "provider_id",
        "resource_id",
        "user_id",
        "target_tenant_id",
        "booking_id",
        "confirmed_by",
    }
)
DATETIME_FIELDS = frozenset(
    {"start_datetime", "end_datetime", "buffer_end_datetime", "created_at", "confirmed_at", "last_reminded_at", "manage_expires_at", "rescheduled_at"}
)
DECIMAL_FIELDS = frozenset({"price"})
SYSTEM_FIELDS = frozenset({"_rid", "_self", "_attachments", "_ts"})


def encode_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime(DATETIME_FORMAT)


def decode_datetime(value: str) -> datetime:
    return datetime.strptime(value, DATETIME_FORMAT).replace(tzinfo=timezone.utc)


def _encode(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):  # before date: datetime subclasses date
        return encode_datetime(value)
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    return value


def _decode_id(value: Any) -> Any:
    if isinstance(value, str) and ObjectId.is_valid(value):
        return ObjectId(value)
    return value


def _decode(value: Any, key: str | None = None) -> Any:
    if value is None:
        return None
    if isinstance(value, dict):
        return {k: _decode(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v, key) for v in value]
    if isinstance(value, str):
        if key in OBJECT_ID_FIELDS:
            return _decode_id(value)
        if key in DATETIME_FIELDS:
            return decode_datetime(value)
        if key in DECIMAL_FIELDS:
            return Decimal(value)
    return value


def to_item(doc: dict[str, Any]) -> dict[str, Any]:
    """Domain document -> Cosmos item. ``_id`` becomes ``id``; ``_etag`` and system fields are dropped."""
    item = _encode(doc)
    if "_id" in item:
        item["id"] = item.pop("_id")
    for key in SYSTEM_FIELDS | {"_etag"}:
        item.pop(key, None)
    return item


def from_item(item: dict[str, Any]) -> dict[str, Any]:
    """Cosmos item -> domain document. ``id`` becomes ``_id``; ``_etag`` is kept."""
    doc = {k: v for k, v in item.items() if k not in SYSTEM_FIELDS}
    if "id" in doc:
        doc["_id"] = _decode_id(doc.pop("id"))
    return {k: (v if k in ("_id", "_etag") else _decode(v, k)) for k, v in doc.items()}
