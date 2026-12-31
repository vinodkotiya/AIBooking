"""Booking email notifications: recipients, data building and fire-and-forget sending."""

from __future__ import annotations

import asyncio
import logging
from decimal import Decimal
from typing import Any, Callable

from bson import ObjectId

from app.domain.timeutil import get_zone, utc_to_local
from app.domain.validation import is_valid_email
from app.email.sender import EmailMessage, EmailSender, get_email_sender
from app.email.templates import BookingEmailData, render_booking_email, safe_text

logger = logging.getLogger(__name__)

_PENDING: set[asyncio.Task] = set()
_AUDIENCES = ("customer", "provider", "admin")


def _as_oid(value: Any) -> ObjectId | None:
    if isinstance(value, ObjectId):
        return value
    try:
        return ObjectId(str(value))
    except Exception:
        return None


def _booking_id(booking: dict) -> str:
    return str(booking.get("_id", booking.get("id", "")))


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


async def resolve_recipients(
    repos, tenant: dict, booking: dict, provider: dict | None
) -> dict[str, list[str]]:
    """{'customer': [...], 'provider': [...], 'admin': [...]} validated and de-duplicated.

    The first audience in order customer, provider, admin that owns an address keeps it.
    """
    raw: dict[str, list[str]] = {"customer": [], "provider": [], "admin": []}
    raw["customer"].append(_clean(booking.get("customer_email")))
    if provider is not None:
        raw["provider"].append(_clean(provider.get("contact_email")))

    notification = _clean(tenant.get("notification_email"))
    if notification:
        raw["admin"].append(notification)
    else:
        tenant_id = tenant.get("_id", tenant.get("id"))
        try:
            async for user in repos.users.query_items(
                query="SELECT * FROM c WHERE c.role = @role",
                parameters=[{"name": "@role", "value": "admin"}],
                partition_key=str(tenant_id),
            ):
                raw["admin"].append(_clean(user.get("email")))
        except Exception as exc:
            logger.error(
                "Could not read admin users for booking %s: %s",
                _booking_id(booking), type(exc).__name__,
            )

    seen: set[str] = set()
    out: dict[str, list[str]] = {a: [] for a in _AUDIENCES}
    for audience in _AUDIENCES:
        for address in raw[audience]:
            if not address:
                continue
            if not is_valid_email(address):
                logger.info(
                    "Skipping invalid %s email address for booking %s",
                    audience, _booking_id(booking),
                )
                continue
            key = address.casefold()
            if key in seen:
                continue
            seen.add(key)
            out[audience].append(address)
    return out


async def build_email_data(
    repos, tenant: dict, booking: dict, event: str, provider: dict | None = None,
    service: dict | None = None,
) -> BookingEmailData | None:
    """Build template data; returns None when required data is missing."""
    tenant_id = _as_oid(booking.get("tenant_id", tenant.get("_id", tenant.get("id"))))
    if tenant_id is None:
        return None
    if service is None:
        sid = _as_oid(booking.get("service_id"))
        if sid is not None:
            service = await repos.scoped("services", tenant_id, "service").get(sid)
    if service is None:
        logger.warning("Service missing for booking %s; email skipped", _booking_id(booking))
        return None

    minutes = int(booking.get("duration_minutes") or booking.get("duration") or 0)

    hide = booking.get("hide_price")
    if hide is None:
        hide = False
        for dp in service.get("duration_prices", []) or []:
            if dp.get("duration_minutes") == minutes:
                hide = bool(dp.get("hide_price", False))
                break

    tz_name = tenant.get("timezone") or "UTC"
    try:
        tz = get_zone(tz_name)
    except ValueError:
        tz_name, tz = "UTC", get_zone("UTC")
    start = booking.get("start_datetime")
    if start is None:
        return None
    start_local = utc_to_local(start, tz)

    price_raw = booking.get("price")
    price = None
    if price_raw is not None:
        try:
            price = Decimal(str(price_raw))
        except Exception:
            price = None

    status = booking.get("status")
    if status not in ("pending", "confirmed", "cancelled"):
        return None

    return BookingEmailData(
        event=event,  # type: ignore[arg-type]
        tenant_name=safe_text(tenant.get("name") or tenant.get("tenant_slug") or ""),
        service_name=safe_text(service.get("name") or ""),
        provider_name=safe_text((provider or {}).get("name") or ""),
        customer_name=safe_text(booking.get("customer_name") or ""),
        start_local=start_local,
        timezone_name=tz_name,
        duration_minutes=minutes,
        status=status,
        price=price,
        currency=safe_text(booking.get("currency") or tenant.get("currency") or "CAD"),
        hide_price=bool(hide),
        payment_url=booking.get("payment_url") or None,
    )


async def _load_tenant(repos, tenant_id: ObjectId) -> dict | None:
    tid = str(tenant_id)
    doc = await repos.tenants.read_item(tid, tid)
    return {**doc, "_id": tenant_id}


async def send_booking_emails(
    repos, tenant_id: ObjectId, booking: dict, event: str, sender: EmailSender | None = None
) -> None:
    """Send the emails for one event. Never raises."""
    bid = _booking_id(booking)
    try:
        tid = _as_oid(tenant_id)
        if tid is None:
            logger.error("Email skipped for booking %s: invalid tenant id", bid)
            return
        tenant = await _load_tenant(repos, tid)
        provider = None
        pid = _as_oid(booking.get("provider_id"))
        if pid is not None:
            provider = await repos.scoped("services", tid, "provider").get(pid)
        data = await build_email_data(repos, tenant, booking, event, provider=provider)
        if data is None:
            logger.warning("Email skipped for booking %s event %s: missing data", bid, event)
            return
        recipients = await resolve_recipients(repos, tenant, booking, provider)
        sender = sender or get_email_sender()
    except Exception as exc:
        logger.error(
            "Email preparation failed for booking %s event %s: %s", bid, event, type(exc).__name__
        )
        return

    for audience in _AUDIENCES:
        try:
            subject, text, html = render_booking_email(data, audience)  # type: ignore[arg-type]
        except Exception as exc:
            logger.error(
                "Email render failed for booking %s event %s audience %s: %s",
                bid, event, audience, type(exc).__name__,
            )
            continue
        for address in recipients.get(audience, []):
            try:
                await sender.send(EmailMessage(to=address, subject=subject, text=text, html=html))
                logger.info(
                    "Email processed booking=%s event=%s audience=%s outcome=ok", bid, event, audience
                )
            except Exception as exc:
                logger.error(
                    "Email send failed booking=%s event=%s audience=%s outcome=error error=%s",
                    bid, event, audience, type(exc).__name__,
                )


def schedule_booking_email(repos, tenant_id, booking: dict, event: str) -> None:
    """Run send_booking_emails in the background. Never raises."""
    try:
        task = asyncio.get_running_loop().create_task(
            send_booking_emails(repos, tenant_id, dict(booking), event)
        )
    except Exception as exc:
        logger.error(
            "Could not schedule email for booking %s: %s", _booking_id(booking), type(exc).__name__
        )
        return
    _PENDING.add(task)
    task.add_done_callback(_PENDING.discard)


async def drain() -> None:
    """Await all scheduled email tasks (tests)."""
    while _PENDING:
        await asyncio.gather(*list(_PENDING), return_exceptions=True)


def register_confirmation_listener(repos) -> Callable[[], None]:
    """Register a listener that schedules the 'confirmed' emails; returns an unregister function."""
    from app.repo import booking_service

    def listener(booking: dict) -> None:
        schedule_booking_email(repos, booking.get("tenant_id"), booking, "confirmed")

    booking_service._confirmed_listeners.append(listener)

    def unregister() -> None:
        try:
            booking_service._confirmed_listeners.remove(listener)
        except ValueError:
            pass

    return unregister
