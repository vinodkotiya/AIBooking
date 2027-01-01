"""Manage tokens: private per-booking links backed by hashed registry documents.

Only the SHA-256 hash of a token is stored. The registry document ``manage:{hash}`` maps the
hash to the tenant and booking, so resolving a token is two point reads.
"""
from __future__ import annotations

import hashlib
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from azure.cosmos.exceptions import CosmosResourceNotFoundError

from app.repo.codec import from_item
from app.repo.registry import registry_doc

logger = logging.getLogger(__name__)

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43,64}$")
MANAGE_TTL = timedelta(days=90)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def registry_key(token_hash: str) -> str:
    return f"manage:{token_hash}"


def expiry_for(end_datetime: datetime) -> datetime:
    return end_datetime + MANAGE_TTL


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo is not None else d.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class ResolvedBooking:
    tenant_id: str
    booking: dict[str, Any]  # domain document (from_item), includes ``_etag``
    etag: str | None


class ManageTokens:
    def __init__(self, repos: Any) -> None:
        self.repos = repos

    async def issue(self, tenant_id: Any, booking_id: Any) -> str:
        """Create a registry document for a new token and return the raw token."""
        token = new_token()
        key = registry_key(hash_token(token))
        doc = registry_doc(key, "manage", str(tenant_id))
        doc["booking_id"] = str(booking_id)
        await self.repos.registry.create_item(doc)
        return token

    async def delete(self, token: str) -> None:
        """Best-effort removal of a token's registry document."""
        try:
            key = registry_key(hash_token(token))
            await self.repos.registry.delete_item(key, key)
        except CosmosResourceNotFoundError:
            pass
        except Exception as e:  # noqa: BLE001 - rollback must never raise
            logger.warning("manage token delete failed: %s", type(e).__name__)

    async def resolve(self, token: Any, now: datetime) -> ResolvedBooking | None:
        """Return the booking for a token, or None when malformed, unknown, mismatched or expired."""
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
            return None
        key = registry_key(hash_token(token))
        try:
            reg = await self.repos.registry.read_item(key, key)
        except CosmosResourceNotFoundError:
            return None
        tenant_id = reg.get("target_tenant_id")
        booking_id = reg.get("booking_id")
        if not tenant_id or not booking_id:
            return None
        try:
            raw = await self.repos.bookings.read_item(str(booking_id), str(tenant_id))
        except CosmosResourceNotFoundError:
            return None
        booking = from_item(raw)
        if str(booking.get("_id")) != str(booking_id):
            return None
        expires = booking.get("manage_expires_at")
        if not isinstance(expires, datetime):
            end = booking.get("end_datetime")
            if not isinstance(end, datetime):
                return None
            expires = expiry_for(end)
        if _aware(now) > _aware(expires):
            return None
        return ResolvedBooking(str(tenant_id), booking, booking.get("_etag"))
