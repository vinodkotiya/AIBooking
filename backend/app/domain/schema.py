"""Pure helpers for schema version 2 documents, booking outcome and public visibility."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable

SCHEMA_VERSION = 2


def is_current(doc: dict) -> bool:
    return doc.get("schema_version") == SCHEMA_VERSION


def booking_outcome(
    booking_type: str, price: Decimal, payment_url: str | None
) -> tuple[str, str | None]:
    """free -> (confirmed, None); prepay and price > 0 -> (pending, url); prepay and 0 -> (confirmed, None)."""
    if booking_type == "prepay" and price > 0:
        return "pending", payment_url
    return "confirmed", None


def _key(value: Any) -> str:
    return str(value)


def _doc_id(doc: dict) -> Any:
    return doc["_id"] if "_id" in doc else doc.get("id")


def visible_providers(providers: Iterable[dict], services: Iterable[dict]) -> list[dict]:
    """Active providers having at least one active service."""
    with_service = {_key(s.get("provider_id")) for s in services if s.get("active", True)}
    return [
        p for p in providers
        if p.get("active", True) and _key(_doc_id(p)) in with_service
    ]


def sort_providers(providers: Iterable[dict]) -> list[dict]:
    """Sort by display_order (missing = 0), then name casefolded, then id."""
    return sorted(
        providers,
        key=lambda p: (
            p.get("display_order") or 0,
            str(p.get("name", "")).casefold(),
            _key(_doc_id(p)),
        ),
    )
