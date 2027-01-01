"""Pure rules for the customer manage link (cutoff, reasons, masking)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

LIVE_STATUSES = ("pending", "confirmed")


@dataclass(frozen=True)
class ManageState:
    can_cancel: bool
    can_reschedule: bool
    reason: str | None  # None | "cancelled" | "past" | "cutoff" | "unavailable"


def booking_ref(booking_id: Any) -> str:
    """Last 8 characters of the booking id, uppercased."""
    return str(booking_id)[-8:].upper()


def mask_email(email: str) -> str:
    """`jane@gmail.com` -> `j***@gmail.com`."""
    local, sep, domain = (email or "").partition("@")
    if not sep:
        return (local[:1] + "***") if local else "***"
    return f"{local[:1]}***@{domain}"


def _status_str(status: Any) -> str:
    return str(getattr(status, "value", status))


def evaluate(
    status: Any,
    start_utc: datetime,
    cutoff_hours: int,
    now: datetime,
    service_ok: bool,
) -> ManageState:
    """Decide what the customer may do. A start exactly at now + cutoff is allowed."""
    if _status_str(status) not in LIVE_STATUSES:
        return ManageState(False, False, "cancelled")
    if start_utc <= now:
        return ManageState(False, False, "past")
    if now + timedelta(hours=cutoff_hours) > start_utc:
        return ManageState(False, False, "cutoff")
    if not service_ok:
        return ManageState(True, False, "unavailable")
    return ManageState(True, True, None)
