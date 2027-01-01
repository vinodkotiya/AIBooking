"""Pure functions that build booking emails (subject, plain text, HTML)."""

from __future__ import annotations

import html as _html
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from app.domain.validation import is_https_url
from app.email.formatting import clock, long_date, short_date, time_range
from app.email.links import book_again_url, map_url

Event = Literal["created", "confirmed", "cancelled", "reminder", "rescheduled"]
Audience = Literal["customer", "provider", "admin"]

DEFAULT_PUBLIC_BASE_URL = "https://booking.onekarma.ai"

_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
_SPACES = re.compile(r"\s+")

# Colors are explicit on every container so dark mode clients keep the text readable.
_PAGE_BG = "#f4f4f5"
_CARD_BG = "#ffffff"
_TEXT = "#111827"
_MUTED = "#4b5563"
_LINE = "#e5e7eb"
_BTN_BG = "#111827"
_BTN_TEXT = "#ffffff"
_FONT = "-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif"

_SUBJECT_LABEL = {
    "confirmed": "Booking Confirmed",
    "pending": "Booking Received – Payment Pending",
    "cancelled": "Booking Cancelled",
    "rescheduled": "Booking Rescheduled",
    "reminder": "Reminder",
}
_EVENT_LABEL = {
    "created": "New booking",
    "confirmed": "Booking confirmed",
    "cancelled": "Booking cancelled",
    "rescheduled": "Booking rescheduled",
    "reminder": "Reminder",
}
_STATUS_LABEL = {
    "pending": "Pending payment",
    "confirmed": "Confirmed",
    "cancelled": "Cancelled",
}


def safe_text(value: object) -> str:
    """Remove CR, LF and other control characters and collapse whitespace."""
    s = "" if value is None else str(value)
    s = _CONTROL.sub(" ", s)
    return _SPACES.sub(" ", s).strip()


def format_price(amount: Decimal | str | int | float | None, currency: str) -> str:
    """Two decimals followed by the currency code, e.g. '45.00 CAD'."""
    d = Decimal(str(amount if amount is not None else 0)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return f"{d:.2f} {safe_text(currency)}".strip()


@dataclass(frozen=True)
class BookingEmailData:
    event: Event
    tenant_name: str
    service_name: str
    provider_name: str
    customer_name: str
    start_local: datetime
    timezone_name: str
    duration_minutes: int
    status: Literal["pending", "confirmed", "cancelled"]
    price: Decimal | None
    currency: str
    hide_price: bool
    payment_url: str | None
    customer_email: str = ""
    customer_phone: str = ""
    end_local: datetime | None = None
    session_type: str = ""
    location: str = ""
    meeting_link: str | None = None
    booking_ref: str = ""
    logo_url: str | None = None
    business_phone: str | None = None
    business_email: str | None = None
    slug: str = ""
    manage_url: str | None = None
    calendar_links: dict[str, str] | None = field(default=None)
    public_base_url: str = DEFAULT_PUBLIC_BASE_URL


@dataclass(frozen=True)
class ManageLinkItem:
    service_name: str
    start_local: datetime
    end_local: datetime
    manage_url: str


# ---------------------------------------------------------------- helpers


def _esc(v: object) -> str:
    return _html.escape(str(v), quote=True)


def _link_ok(url: str | None) -> bool:
    """https only, or http on localhost / 127.0.0.1 (local development)."""
    if not url:
        return False
    if is_https_url(url):
        return True
    return url.startswith(("http://localhost", "http://127.0.0.1"))


def _localize(d: datetime, tz_name: str) -> datetime:
    if d.tzinfo is not None:
        return d
    try:
        return d.replace(tzinfo=ZoneInfo(tz_name))
    except Exception:  # noqa: BLE001 - unknown zone: leave naive (abbreviation falls back to UTC)
        return d


def _times(data: BookingEmailData) -> tuple[datetime, datetime]:
    start = _localize(data.start_local, data.timezone_name)
    end = data.end_local or (data.start_local + timedelta(minutes=data.duration_minutes))
    return start, _localize(end, data.timezone_name)


def _first_name(name: str) -> str:
    parts = name.split()
    return parts[0] if parts else name


def _subject_label(data: BookingEmailData) -> str:
    if data.event == "created":
        return _SUBJECT_LABEL["pending" if data.status == "pending" else "confirmed"]
    return _SUBJECT_LABEL[data.event]


def render_subject(data: BookingEmailData) -> str:
    start, _ = _times(data)
    label = _subject_label(data)
    return safe_text(f"{label}: {data.service_name} – {short_date(start)} at {clock(start)}")


def _headline(data: BookingEmailData) -> str:
    if data.event == "cancelled":
        return "Your booking was cancelled"
    if data.event == "rescheduled":
        return "Your booking was rescheduled"
    if data.event == "reminder":
        return "Reminder: your upcoming booking"
    if data.event == "created" and data.status == "pending":
        return "We received your booking"
    return "Your booking is confirmed"


def _status_line(data: BookingEmailData) -> str:
    return f"Status: {_STATUS_LABEL.get(data.status, data.status)}"


def _price_text(data: BookingEmailData, audience: Audience) -> str | None:
    if audience == "customer" and data.hide_price:
        return "Price on request"
    if data.price is not None:
        return format_price(data.price, data.currency)
    return None


@dataclass
class _Row:
    label: str
    text: str
    html: str


def _location_row(data: BookingEmailData) -> _Row | None:
    if data.session_type == "online":
        if data.status == "confirmed" and data.meeting_link:
            link = data.meeting_link
            html = (
                f'<a href="{_esc(link)}" style="color:{_TEXT};">{_esc(link)}</a>'
                if is_https_url(link)
                else _esc(link)
            )
            return _Row("Location", link, html)
        return _Row("Location", "Online", "Online")
    if data.location:
        m = map_url(data.location)
        html = _esc(data.location)
        text = data.location
        if m:
            html += f' (<a href="{_esc(m)}" style="color:{_TEXT};">Map</a>)'
            text += f" ({m})"
        return _Row("Location", text, html)
    return None


def _rows(data: BookingEmailData, audience: Audience) -> list[_Row]:
    start, end = _times(data)
    rows = [
        _Row("Service", data.service_name, _esc(data.service_name)),
        _Row("Date", long_date(start), _esc(long_date(start))),
        _Row("Time", time_range(start, end), _esc(time_range(start, end))),
        _Row("Provider", data.provider_name, _esc(data.provider_name)),
    ]
    loc = _location_row(data)
    if loc:
        rows.append(loc)
    price = _price_text(data, audience)
    if price:
        rows.append(_Row("Price", price, _esc(price)))
    if data.booking_ref:
        rows.append(_Row("Booking ID", data.booking_ref, _esc(data.booking_ref)))
    return rows


def _footer_lines(data_name: str, phone: str | None, email: str | None) -> list[str]:
    lines = []
    if phone:
        lines.append(f"Questions? Reply to this email or call us at {phone}")
    else:
        lines.append("Questions? Reply to this email.")
    if email:
        lines.append(f"Email: {email}")
    lines.append(f"Thank you, {data_name}")
    lines.append(f"You're receiving this email because you booked an appointment at {data_name}.")
    return lines


# ---------------------------------------------------------------- html blocks


def _td(content: str, extra: str = "", color: str = _TEXT, bg: str = _CARD_BG) -> str:
    return (
        f'<td bgcolor="{bg}" style="background-color:{bg};color:{color};'
        f'font-family:{_FONT};{extra}">{content}</td>'
    )


def _logo(logo_url: str | None, name: str) -> str:
    if not is_https_url(logo_url):
        return ""
    return (
        f'<img src="{_esc(logo_url)}" alt="{_esc(name)}" height="40" '
        'style="display:block;margin:0 auto 8px auto;max-height:40px;border:0;">'
    )


def _button(label: str, url: str) -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="margin:0 0 8px 0;"><tr><td align="center" bgcolor="{_BTN_BG}" '
        f'style="background-color:{_BTN_BG};border-radius:6px;">'
        f'<a href="{_esc(url)}" style="display:block;padding:12px 16px;color:{_BTN_TEXT};'
        f'background-color:{_BTN_BG};font-family:{_FONT};font-size:15px;font-weight:600;'
        f'text-decoration:none;border-radius:6px;">{_esc(label)}</a></td></tr></table>'
    )


def _shell(tenant: str, logo_url: str | None, inner: str, footer: list[str], title: str) -> str:
    footer_html = "".join(
        f'<p style="margin:0 0 6px 0;font-size:13px;line-height:18px;color:{_MUTED};">'
        f"{_esc(line)}</p>"
        for line in footer
    )
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        '<meta name="supported-color-schemes" content="light dark">'
        f"<title>{_esc(title)}</title></head>"
        f'<body bgcolor="{_PAGE_BG}" style="margin:0;padding:0;background-color:{_PAGE_BG};'
        f'color:{_TEXT};">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'bgcolor="{_PAGE_BG}" style="background-color:{_PAGE_BG};"><tr>'
        f'<td align="center" bgcolor="{_PAGE_BG}" style="background-color:{_PAGE_BG};'
        'padding:16px 8px;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'bgcolor="{_CARD_BG}" style="max-width:600px;width:100%;background-color:{_CARD_BG};'
        f'color:{_TEXT};border-radius:8px;">'
        # header
        f'<tr>{_td(_logo(logo_url, tenant) + f"""<div style="font-size:20px;font-weight:700;">{_esc(tenant)}</div>""", "padding:24px 24px 8px 24px;text-align:center;")}</tr>'
        f'<tr>{_td(inner, "padding:8px 24px 16px 24px;font-size:15px;line-height:22px;")}</tr>'
        f'<tr>{_td(f"""<hr style="border:0;border-top:1px solid {_LINE};margin:0 0 16px 0;">""" + footer_html + _logo(logo_url, tenant), "padding:0 24px 24px 24px;text-align:center;", _MUTED)}</tr>'
        "</table></td></tr></table></body></html>"
    )


# ---------------------------------------------------------------- booking email


def render_booking_email(data: BookingEmailData, audience: Audience) -> tuple[str, str, str]:
    """Return (subject, plain_text, html)."""
    subject = render_subject(data)
    headline = _headline(data)
    status_line = _status_line(data)
    rows = _rows(data, audience)
    tenant = data.tenant_name
    cancelled = data.status == "cancelled" or data.event == "cancelled"
    customer = audience == "customer"

    payment = (
        str(data.payment_url)
        if customer and data.status == "pending" and is_https_url(data.payment_url)
        else None
    )

    # Customer links (never for provider/admin, never calendar/manage when cancelled).
    actions: list[tuple[str, str]] = []
    cal: list[tuple[str, str]] = []
    again: str | None = None
    if customer:
        if cancelled:
            if data.slug and _link_ok(data.public_base_url):
                url = book_again_url(data.public_base_url, data.slug)
                if _link_ok(url):
                    again = url
        else:
            mu = data.manage_url
            if mu and _link_ok(mu):
                actions = [
                    ("Manage booking", mu),
                    ("Reschedule", f"{mu}?action=reschedule"),
                    ("Cancel booking", f"{mu}?action=cancel"),
                ]
            links = data.calendar_links or {}
            for key, label in (
                ("google", "Google Calendar"),
                ("outlook", "Outlook"),
                ("ics", "Apple / ICS"),
            ):
                if links.get(key) and _link_ok(links[key]):
                    cal.append((label, links[key]))

    # Lead line.
    if customer:
        lead = f"Hi {_first_name(data.customer_name)},"
        intro = (
            "Here are the details of your upcoming appointment."
            if not cancelled
            else "Here are the details of the cancelled appointment."
        )
    else:
        who = ", ".join(p for p in (data.customer_email, data.customer_phone) if p)
        lead = f"{_EVENT_LABEL[data.event]} from {data.customer_name}" + (
            f" ({who})" if who else ""
        )
        intro = ""

    footer = _footer_lines(tenant, data.business_phone, data.business_email)

    # ---- plain text
    t: list[str] = [lead, ""]
    if intro:
        t += [intro, ""]
    t += [headline, status_line, ""]
    t += [f"{r.label}: {r.text}" for r in rows]
    if payment:
        t += ["", f"Payment link: {payment}"]
    if actions:
        t += [""] + [f"{label}: {url}" for label, url in actions]
    if cal:
        t += ["", "Add to calendar:"] + [f"{label}: {url}" for label, url in cal]
    if again:
        t += ["", f"Book again: {again}"]
    t += [""] + footer
    text = "\n".join(t) + "\n"

    # ---- html
    parts: list[str] = [
        f'<p style="margin:0 0 12px 0;font-size:16px;font-weight:600;">{_esc(lead)}</p>'
    ]
    if intro:
        parts.append(f'<p style="margin:0 0 16px 0;">{_esc(intro)}</p>')
    mark = "✗" if cancelled else "✓"
    parts.append(
        f'<p style="margin:0 0 4px 0;font-size:18px;font-weight:700;">{mark} {_esc(headline)}</p>'
        f'<p style="margin:0 0 16px 0;color:{_MUTED};">{_esc(status_line)}</p>'
    )
    row_html = "".join(
        f'<tr><td valign="top" width="30%" bgcolor="{_CARD_BG}" style="background-color:{_CARD_BG};'
        f"color:{_MUTED};font-family:{_FONT};font-size:14px;padding:8px 8px 8px 0;"
        f'border-top:1px solid {_LINE};">{_esc(r.label)}</td>'
        f'<td valign="top" bgcolor="{_CARD_BG}" style="background-color:{_CARD_BG};'
        f"color:{_TEXT};font-family:{_FONT};font-size:15px;padding:8px 0;"
        f'border-top:1px solid {_LINE};">{r.html}</td></tr>'
        for r in rows
    )
    parts.append(
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'bgcolor="{_CARD_BG}" style="background-color:{_CARD_BG};margin:0 0 16px 0;">'
        f"{row_html}</table>"
    )
    if payment:
        parts.append(_button("Payment link", payment))
    for label, url in actions:
        parts.append(_button(label, url))
    if cal:
        links_html = " &nbsp;|&nbsp; ".join(
            f'<a href="{_esc(url)}" style="color:{_TEXT};">{_esc(label)}</a>' for label, url in cal
        )
        parts.append(
            f'<p style="margin:8px 0 0 0;font-size:14px;color:{_MUTED};">Add to calendar: '
            f"{links_html}</p>"
        )
    if again:
        parts.append(_button("Book again", again))

    html = _shell(tenant, data.logo_url, "".join(parts), footer, subject)
    return subject, text, html


# ---------------------------------------------------------------- manage links email


def render_manage_links_email(
    tenant_name: str,
    logo_url: str | None,
    business_phone: str | None,
    business_email: str | None,
    items: Sequence[ManageLinkItem],
) -> tuple[str, str, str]:
    """Email that lists upcoming bookings with their manage links."""
    subject = safe_text(f"Your upcoming bookings with {tenant_name}")
    footer = _footer_lines(tenant_name, business_phone, business_email)
    lines = ["Here are the links to manage your upcoming bookings.", ""]
    parts = [
        f'<p style="margin:0 0 16px 0;">Here are the links to manage your upcoming bookings.</p>'
    ]
    for it in items:
        start = it.start_local
        when = f"{long_date(start)}, {time_range(start, it.end_local)}"
        lines += [it.service_name, when, f"Manage booking: {it.manage_url}", ""]
        link = (
            f'<a href="{_esc(it.manage_url)}" style="color:{_TEXT};">Manage booking</a>'
            if _link_ok(it.manage_url)
            else _esc(it.manage_url)
        )
        parts.append(
            f'<p style="margin:0 0 16px 0;"><strong>{_esc(it.service_name)}</strong><br>'
            f"{_esc(when)}<br>{link}</p>"
        )
    text = "\n".join(lines + footer) + "\n"
    return subject, text, _shell(tenant_name, logo_url, "".join(parts), footer, subject)
