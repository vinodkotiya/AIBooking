"""Booking creation/cancellation using per-cell claim documents (race-free in Cosmos)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from azure.core import MatchConditions
from azure.cosmos.exceptions import (
    CosmosAccessConditionFailedError,
    CosmosResourceExistsError,
    CosmosResourceNotFoundError,
)
from bson import ObjectId

from app.repo.claims import claim_cells, claim_id
from app.repo.codec import from_item, to_item
from app.repo.container import Container

logger = logging.getLogger(__name__)

ORPHAN_AGE = timedelta(seconds=60)


class SlotTaken(Exception):
    pass


class AlreadyCancelled(Exception):
    pass


class BookingNotFound(Exception):
    pass


class BookingService:
    def __init__(self, bookings: Container, slot_claims: Container) -> None:
        self.bookings = bookings
        self.slot_claims = slot_claims

    async def _acquire(
        self,
        tenant_id: ObjectId,
        resource_id: ObjectId,
        cell: int,
        booking_id: ObjectId,
        now: datetime,
        held: list[str],
    ) -> None:
        cid = claim_id(resource_id, cell)
        pk = str(tenant_id)
        body = to_item(
            {
                "_id": cid,
                "tenant_id": tenant_id,
                "resource_id": resource_id,
                "cell": cell,
                "booking_id": booking_id,
                "created_at": now,
            }
        )
        for attempt in (0, 1):
            try:
                await self.slot_claims.create_item(body)
                held.append(cid)
                return
            except CosmosResourceExistsError:
                if attempt == 1 or not await self._reclaim_orphan(cid, pk, now):
                    raise SlotTaken()

    async def _reclaim_orphan(self, cid: str, pk: str, now: datetime) -> bool:
        try:
            existing = from_item(await self.slot_claims.read_item(cid, pk))
        except CosmosResourceNotFoundError:
            return True  # vanished meanwhile; retry create
        created = existing.get("created_at")
        if created is None or now - created < ORPHAN_AGE:
            return False
        owner = existing.get("booking_id")
        orphan = True
        if owner is not None:
            try:
                b = await self.bookings.read_item(str(owner), pk)
                orphan = b.get("status") == "cancelled"
            except CosmosResourceNotFoundError:
                orphan = True
        if not orphan:
            return False
        try:
            await self.slot_claims.delete_item(
                cid, pk, etag=existing.get("_etag"), match_condition=MatchConditions.IfNotModified
            )
        except CosmosResourceNotFoundError:
            pass
        except CosmosAccessConditionFailedError:
            return False
        return True

    async def _release(self, tenant_id: ObjectId, ids: list[str]) -> None:
        for cid in ids:
            try:
                await self.slot_claims.delete_item(cid, str(tenant_id))
            except CosmosResourceNotFoundError:
                pass
            except Exception:  # best effort; orphan rule reclaims later
                logger.exception("failed to release claim %s", cid)

    async def create_booking(
        self,
        tenant_id: ObjectId,
        resource_id: ObjectId,
        booking_doc: dict[str, Any],
        start_utc: datetime,
        buffer_end_utc: datetime,
        now: datetime,
    ) -> dict[str, Any]:
        doc = dict(booking_doc)
        booking_id = doc.get("_id") or ObjectId()
        doc["_id"] = booking_id
        doc["tenant_id"] = tenant_id
        held: list[str] = []
        try:
            for cell in claim_cells(start_utc, buffer_end_utc):
                await self._acquire(tenant_id, resource_id, cell, booking_id, now, held)
            await self.bookings.create_item(to_item(doc))
        except BaseException:
            await self._release(tenant_id, held)
            raise
        return doc

    async def cancel_booking(self, tenant_id: ObjectId, booking_id: ObjectId) -> dict[str, Any]:
        pk = str(tenant_id)
        try:
            raw = await self.bookings.read_item(str(booking_id), pk)
        except CosmosResourceNotFoundError:
            raise BookingNotFound()
        doc = from_item(raw)
        if doc.get("status") == "cancelled":
            raise AlreadyCancelled()
        etag = raw.get("_etag")
        doc["status"] = "cancelled"
        try:
            saved = await self.bookings.replace_item(
                str(booking_id),
                to_item(doc),
                etag=etag,
                match_condition=MatchConditions.IfNotModified,
            )
        except CosmosAccessConditionFailedError:
            raise AlreadyCancelled()
        except CosmosResourceNotFoundError:
            raise BookingNotFound()
        updated = from_item(saved)
        start = doc["start_datetime"]
        buf = doc.get("buffer_end_datetime") or doc["end_datetime"]
        resource_id = doc.get("resource_id")
        await self._release(
            tenant_id, [claim_id(resource_id, c) for c in claim_cells(start, buf)]
        )
        return updated
