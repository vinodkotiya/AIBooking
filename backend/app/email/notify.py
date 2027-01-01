"""Booking email notifications: recipients, data building and fire-and-forget sending."""

from __future__ import annotations

import asyncio
import dataclasses
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable
from urllib.parse import urlparse

from azure.core import MatchConditions
from bson import ObjectId

from app.config import get_settings
from app.domain.manage_rules import booking_ref as make_booking_ref
from app.domain.timeutil import get_zone, utc_to_local
from app.domain.validation import is_https_url, is_valid_email
from app.email.ics import IcsEvent, build_ics
from app.email.links import CalendarEvent
from app.email.links import calendar_links as build_calendar_links
from app.email.links import manage_url as build_manage_url
from app.email.sender import EmailAttachment, EmailMessage, EmailSender, get_email_sender
from app.email.templates import (
    BookingEmailData,
    ManageLinkItem,
    render_booking_email,
    render_manage_links_email,
    safe_text,
)
from app.repo.codec import from_item, to_item
from app.repo.manage_tokens import ManageTokens, expiry_for, hash_token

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


def resolve_reply_to(tenant: dict) -> str | None:
    """business_email if valid, else notification_email if valid, else None."""
    for key in ("business_email", "notification_email"):
        value = _clean(tenant.get(key))
        if value and is_valid_email(value):
            return value
    return None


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
    end = booking.get("end_datetime")
    end_local = utc_to_local(end, tz) if end is not None else None
    online = service.get("session_type") == "online"
    status_now = booking.get("status")
    logo = tenant.get("logo_url")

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
        customer_email=_clean(booking.get("customer_email")),
        customer_phone=safe_text(booking.get("customer_phone") or ""),
        end_local=end_local,
        session_type=safe_text(service.get("session_type") or ""),
        location="" if online else safe_text(service.get("location") or ""),
        meeting_link=(service.get("meeting_link") or None)
        if online and status_now == "confirmed"
        else None,
        booking_ref=make_booking_ref(_booking_id(booking)),
        logo_url=logo if is_https_url(logo) else None,
        business_phone=_clean(tenant.get("business_phone")) or None,
        business_email=_clean(tenant.get("business_email")) or None,
        slug=safe_text(tenant.get("tenant_slug") or tenant.get("slug") or ""),
        public_base_url=get_settings().public_base_url_clean,
    )


async def _load_tenant(repos, tenant_id: ObjectId) -> dict | None:
    tid = str(tenant_id)
    doc = await repos.tenants.read_item(tid, tid)
    return {**doc, "_id": tenant_id}


async def _store_token_hash(repos, tenant_id: ObjectId, booking: dict, token: str) -> None:
    """Persist manage_token_hash/manage_expires_at on an old booking (etag replace, one retry)."""
    bid = _booking_id(booking)
    for attempt in range(2):
        try:
            raw = await repos.bookings.read_item(bid, str(tenant_id))
            doc = from_item(raw)
            if doc.get("manage_token_hash"):
                return
            end = doc.get("end_datetime")
            if not isinstance(end, datetime):
                return
            doc["manage_token_hash"] = hash_token(token)
            doc["manage_expires_at"] = expiry_for(end)
            await repos.bookings.replace_item(
                bid,
                to_item(doc),
                etag=raw.get("_etag"),
                match_condition=MatchConditions.IfNotModified,
            )
            return
        except Exception as exc:
            if attempt == 1:
                logger.error(
                    "Storing manage token hash failed for booking %s: %s", bid, type(exc).__name__
                )


async def _issue_token(repos, tenant_id: ObjectId, booking: dict) -> str | None:
    """Issue an additional manage token; None (logged) on failure."""
    bid = _booking_id(booking)
    try:
        token = await ManageTokens(repos).issue(tenant_id, bid)
    except Exception as exc:
        logger.error("Manage token issue failed for booking %s: %s", bid, type(exc).__name__)
        return None
    if not booking.get("manage_token_hash"):
        await _store_token_hash(repos, tenant_id, booking, token)
    return token


def _utc_end(booking: dict, minutes: int) -> datetime:
    end = booking.get("end_datetime")
    if isinstance(end, datetime):
        return end
    return booking["start_datetime"] + timedelta(minutes=minutes)


def _build_ics_attachment(
    data: BookingEmailData, booking: dict, token: str, base: str
) -> EmailAttachment | None:
    try:
        summary = data.service_name
        if data.tenant_name:
            summary = f"{data.service_name} - {data.tenant_name}"
        ev = IcsEvent(
            booking_id=_booking_id(booking),
            host=urlparse(base).hostname or "localhost",
            start=booking["start_datetime"],
            end=_utc_end(booking, data.duration_minutes),
            summary=summary,
            location=data.location or data.meeting_link or "",
            description=f"Manage your booking: {build_manage_url(base, token)}",
            status=data.status,
            reschedule_count=int(booking.get("reschedule_count") or 0),
            now=datetime.now(timezone.utc),
        )
        return EmailAttachment(
            name=f"booking-{data.booking_ref}.ics",
            content_type="text/calendar",
            content=build_ics(ev).encode("utf-8"),
        )
    except Exception as exc:
        logger.error(
            "ICS build failed for booking %s: %s", _booking_id(booking), type(exc).__name__
        )
        return None


async def _with_manage_links(
    repos, tid: ObjectId, booking: dict, data: BookingEmailData, manage_token: str | None
) -> tuple[BookingEmailData, EmailAttachment | None]:
    """Add manage URL, calendar links and the .ics attachment for the customer email."""
    bid = _booking_id(booking)
    try:
        token = manage_token or await _issue_token(repos, tid, booking)
        if not token:
            return data, None
        base = data.public_base_url
        m_url = build_manage_url(base, token)
        cal = CalendarEvent(
            title=data.service_name,
            start=booking["start_datetime"],
            end=_utc_end(booking, data.duration_minutes),
            location=data.location or data.meeting_link or "",
            description=f"Manage your booking: {m_url}",
        )
        data = dataclasses.replace(
            data, manage_url=m_url, calendar_links=build_calendar_links(base, token, cal)
        )
        return data, _build_ics_attachment(data, booking, token, base)
    except Exception as exc:
        logger.error("Manage links failed for booking %s: %s", bid, type(exc).__name__)
        return data, None


async def send_booking_emails(
    repos, tenant_id: ObjectId, booking: dict, event: str, sender: EmailSender | None = None,
    manage_token: str | None = None,
) -> None:
    """Send the emails for one event. Never raises."""
    bid = _booking_id(booking)
    attachment: EmailAttachment | None = None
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
        reply_to = resolve_reply_to(tenant)
    except Exception as exc:
        logger.error(
            "Email preparation failed for booking %s event %s: %s", bid, event, type(exc).__name__
        )
        return

    # One token per send event, only for the customer audience of non-cancelled emails.
    if event != "cancelled" and data.status != "cancelled" and recipients.get("customer"):
        data, attachment = await _with_manage_links(repos, tid, booking, data, manage_token)

    for audience in _AUDIENCES:
        try:
            subject, text, html = render_booking_email(data, audience)  # type: ignore[arg-type]
        except Exception as exc:
            logger.error(
                "Email render failed for booking %s event %s audience %s: %s",
                bid, event, audience, type(exc).__name__,
            )
            continue
        attachments = (attachment,) if (audience == "customer" and attachment) else ()
        for address in recipients.get(audience, []):
            try:
                await sender.send(
                    EmailMessage(
                        to=address, subject=subject, text=text, html=html,
                        reply_to=reply_to, attachments=attachments,
                    )
                )
                logger.info(
                    "Email processed booking=%s event=%s audience=%s outcome=ok", bid, event, audience
                )
            except Exception as exc:
                logger.error(
                    "Email send failed booking=%s event=%s audience=%s outcome=error error=%s",
                    bid, event, audience, type(exc).__name__,
                )


def schedule_booking_email(
    repos, tenant_id, booking: dict, event: str, manage_token: str | None = None
) -> None:
    """Run send_booking_emails in the background. Never raises."""
    try:
        task = asyncio.get_running_loop().create_task(
            send_booking_emails(repos, tenant_id, dict(booking), event, manage_token=manage_token)
        )
    except Exception as exc:
        logger.error(
            "Could not schedule email for booking %s: %s", _booking_id(booking), type(exc).__name__
        )
        return
    _PENDING.add(task)
    task.add_done_callback(_PENDING.discard)


async def send_manage_links_email(
    repos, tenant: dict, email: str, bookings: list[dict], sender: EmailSender | None = None
) -> None:
    """Send one email listing a manage link per booking. Never raises; nothing sent when empty."""
    try:
        if not bookings:
            return
        tid = _as_oid(tenant.get("_id", tenant.get("id")))
        if tid is None:
            return
        base = get_settings().public_base_url_clean
        try:
            tz = get_zone(tenant.get("timezone") or "UTC")
        except ValueError:
            tz = get_zone("UTC")
        items: list[ManageLinkItem] = []
        for b in bookings:
            start = b.get("start_datetime")
            if not isinstance(start, datetime):
                continue
            token = await _issue_token(repos, tid, b)
            if not token:
                continue
            service = None
            sid = _as_oid(b.get("service_id"))
            if sid is not None:
                service = await repos.scoped("services", tid, "service").get(sid)
            minutes = int(b.get("duration_minutes") or 0)
            items.append(
                ManageLinkItem(
                    service_name=safe_text((service or {}).get("name") or "Booking"),
                    start_local=utc_to_local(start, tz),
                    end_local=utc_to_local(_utc_end(b, minutes), tz),
                    manage_url=build_manage_url(base, token),
                )
            )
        if not items:
            return
        logo = tenant.get("logo_url")
        subject, text, html = render_manage_links_email(
            safe_text(tenant.get("name") or tenant.get("tenant_slug") or ""),
            logo if is_https_url(logo) else None,
            _clean(tenant.get("business_phone")) or None,
            _clean(tenant.get("business_email")) or None,
            items,
        )
        sender = sender or get_email_sender()
        await sender.send(
            EmailMessage(
                to=email, subject=subject, text=text, html=html,
                reply_to=resolve_reply_to(tenant),
            )
        )
        logger.info("Manage links email processed items=%d outcome=ok", len(items))
    except Exception as exc:
        logger.error("Manage links email failed: %s", type(exc).__name__)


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
