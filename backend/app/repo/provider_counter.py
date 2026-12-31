"""Increment a provider's private booking counter with an etag-guarded read-replace."""
from __future__ import annotations

from azure.core import MatchConditions
from azure.cosmos.exceptions import CosmosAccessConditionFailedError
from bson import ObjectId

from app.repo.codec import from_item, to_item


async def increment_booking_count(
    repos, tenant_id: ObjectId, provider_id: ObjectId, attempts: int = 3
) -> None:
    """Set booking_count = (booking_count or 0) + 1. Retries on etag conflicts.

    Raises after the last failed attempt; the caller logs.
    """
    pk = str(tenant_id)
    for attempt in range(attempts):
        raw = await repos.services.read_item(str(provider_id), pk)
        doc = from_item(raw)
        doc["booking_count"] = int(doc.get("booking_count") or 0) + 1
        try:
            await repos.services.replace_item(
                str(provider_id),
                to_item(doc),
                etag=raw.get("_etag"),
                match_condition=MatchConditions.IfNotModified,
            )
            return
        except CosmosAccessConditionFailedError:
            if attempt == attempts - 1:
                raise
