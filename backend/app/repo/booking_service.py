"""Booking creation/cancellation using per-cell claim documents (race-free in Cosmos)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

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
from app.repo.manage_tokens import expiry_for

logger = logging.getLogger(__name__)

ORPHAN_AGE = timedelta(seconds=60)


class SlotTaken(Exception):
    pass


class AlreadyCancelled(Exception):
    pass


class BookingNotFound(Exception):
    pass


class RescheduleConflict(Exception):
    pass


class NotReschedulable(Exception):
    pass


class AlreadyConfirmed(Exception):
    pass


class CancelledNotConfirmable(Exception):
    pass


class CancelledNotRemindable(Exception):
    pass


class RemindTooSoon(Exception):
    pass


REMIND_INTERVAL = timedelta(seconds=60)

_confirmed_listeners: list[Callable[[dict[str, Any]], None]] = []


def on_booking_confirmed(booking: dict[str, Any]) -> None:
    """Trigger point for confirmation emails: calls every registered listener.

    A listener error is logged and does not stop the remaining listeners.
    """
    for listener in list(_confirmed_listeners):
        try:
            listener(booking)
        except Exception:
            logger.exception("booking confirmed listener failed")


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
        resource_id = doc.get("provider_id") or doc.get("resource_id")
        await self._release(
            tenant_id, [claim_id(resource_id, c) for c in claim_cells(start, buf)]
        )
        return updated

    async def reschedule_booking(
        self,
        tenant_id: ObjectId,
        booking_id: ObjectId,
        resource_id: ObjectId,
        new_start: datetime,
        new_end: datetime,
        new_buffer_end: datetime,
        now: datetime,
    ) -> dict[str, Any]:
        """Move a live booking: claim new cells, etag replace, then release unused old cells."""
        pk = str(tenant_id)
        try:
            raw = await self.bookings.read_item(str(booking_id), pk)
        except CosmosResourceNotFoundError:
            raise BookingNotFound()
        doc = from_item(raw)
        if doc.get("status") == "cancelled":
            raise NotReschedulable()
        old_start = doc["start_datetime"]
        old_buf = doc.get("buffer_end_datetime") or doc["end_datetime"]
        old_resource = doc.get("provider_id") or doc.get("resource_id") or resource_id
        old_cells = set(claim_cells(old_start, old_buf))
        new_cells = list(claim_cells(new_start, new_buffer_end))
        held: list[str] = []
        try:
            for cell in new_cells:
                if old_resource == resource_id and cell in old_cells:
                    continue
                await self._acquire(tenant_id, resource_id, cell, booking_id, now, held)
        except SlotTaken:
            await self._release(tenant_id, held)
            raise RescheduleConflict()
        except BaseException:
            await self._release(tenant_id, held)
            raise
        doc["start_datetime"] = new_start
        doc["end_datetime"] = new_end
        doc["buffer_end_datetime"] = new_buffer_end
        doc["rescheduled_at"] = now
        doc["reschedule_count"] = int(doc.get("reschedule_count") or 0) + 1
        doc["manage_expires_at"] = expiry_for(new_end)
        try:
            saved = await self.bookings.replace_item(
                str(booking_id),
                to_item(doc),
                etag=raw.get("_etag"),
                match_condition=MatchConditions.IfNotModified,
            )
        except CosmosAccessConditionFailedError:
            await self._release(tenant_id, held)
            raise RescheduleConflict()
        except CosmosResourceNotFoundError:
            await self._release(tenant_id, held)
            raise BookingNotFound()
        except BaseException:
            await self._release(tenant_id, held)
            raise
        keep = {claim_id(resource_id, c) for c in new_cells}
        stale = [
            cid
            for cid in (claim_id(old_resource, c) for c in old_cells)
            if cid not in keep
        ]
        await self._release(tenant_id, stale)
        return from_item(saved)

    async def confirm_booking(
        self, tenant_id: ObjectId, booking_id: ObjectId, admin_id: ObjectId
    ) -> dict[str, Any]:
        pk = str(tenant_id)
        try:
            raw = await self.bookings.read_item(str(booking_id), pk)
        except CosmosResourceNotFoundError:
            raise BookingNotFound()
        doc = from_item(raw)
        self._check_confirmable(doc)
        etag = raw.get("_etag")
        doc["status"] = "confirmed"
        doc["confirmed_at"] = datetime.now(timezone.utc)
        doc["confirmed_by"] = admin_id
        try:
            saved = await self.bookings.replace_item(
                str(booking_id),
                to_item(doc),
                etag=etag,
                match_condition=MatchConditions.IfNotModified,
            )
        except CosmosAccessConditionFailedError:
            try:
                current = from_item(await self.bookings.read_item(str(booking_id), pk))
            except CosmosResourceNotFoundError:
                raise BookingNotFound()
            self._check_confirmable(current)
            raise AlreadyConfirmed()  # unexpected: still pending after a conflict
        except CosmosResourceNotFoundError:
            raise BookingNotFound()
        updated = from_item(saved)
        try:
            on_booking_confirmed(updated)
        except Exception:
            logger.exception("on_booking_confirmed hook failed for %s", booking_id)
        return updated

    async def mark_reminded(
        self, tenant_id: ObjectId, booking_id: ObjectId, now: datetime
    ) -> dict[str, Any]:
        """Record a reminder; allow at most one per REMIND_INTERVAL (etag-guarded)."""
        pk = str(tenant_id)
        try:
            raw = await self.bookings.read_item(str(booking_id), pk)
        except CosmosResourceNotFoundError:
            raise BookingNotFound()
        doc = from_item(raw)
        if doc.get("status") == "cancelled":
            raise CancelledNotRemindable()
        last = doc.get("last_reminded_at")
        if isinstance(last, datetime):
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            if now - last < REMIND_INTERVAL:
                raise RemindTooSoon()
        doc["last_reminded_at"] = now
        try:
            saved = await self.bookings.replace_item(
                str(booking_id),
                to_item(doc),
                etag=raw.get("_etag"),
                match_condition=MatchConditions.IfNotModified,
            )
        except CosmosAccessConditionFailedError:
            raise RemindTooSoon()
        except CosmosResourceNotFoundError:
            raise BookingNotFound()
        return from_item(saved)

    @staticmethod
    def _check_confirmable(doc: dict[str, Any]) -> None:
        status = doc.get("status")
        if status == "confirmed":
            raise AlreadyConfirmed()
        if status == "cancelled":
            raise CancelledNotConfirmable()
