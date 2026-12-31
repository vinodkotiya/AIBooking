"""Pure functions that build booking emails (subject, plain text, HTML)."""

from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from app.domain.validation import is_https_url

Event = Literal["created", "confirmed", "cancelled", "reminder"]
Audience = Literal["customer", "provider", "admin"]

_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
_SPACES = re.compile(r"\s+")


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


def _headline(data: BookingEmailData) -> str:
    if data.event == "cancelled":
        return "Booking cancelled"
    if data.event == "reminder":
        return f"Reminder: booking is {data.status}"
    if data.event == "created" and data.status == "pending":
        return "Payment awaiting confirmation"
    return "Booking confirmed"


def render_booking_email(data: BookingEmailData, audience: Audience) -> tuple[str, str, str]:
    """Return (subject, plain_text, html)."""
    headline = _headline(data)
    tenant = safe_text(data.tenant_name)
    subject = safe_text(f"{headline} - {data.service_name} - {tenant}")

    when = f"{data.start_local.strftime('%Y-%m-%d %H:%M')} {safe_text(data.timezone_name)}"
    rows: list[tuple[str, str]] = [
        ("Business", data.tenant_name),
        ("Service", data.service_name),
        ("Provider", data.provider_name),
        ("Customer", data.customer_name),
        ("Date and time", when),
        ("Duration", f"{data.duration_minutes} minutes"),
        ("Status", data.status),
    ]
    if audience == "customer" and data.hide_price:
        rows.append(("Price", "Price on request"))
    elif data.price is not None:
        rows.append(("Price", format_price(data.price, data.currency)))

    link = None
    if audience == "customer" and data.status == "pending" and is_https_url(data.payment_url):
        link = str(data.payment_url)

    text_lines = [headline, ""]
    text_lines += [f"{k}: {v}" for k, v in rows]
    if link:
        text_lines += ["", f"Payment link: {link}"]
    text = "\n".join(text_lines) + "\n"

    esc = lambda v: _html.escape(str(v), quote=True)  # noqa: E731
    html_rows = "".join(
        f"<tr><th align=\"left\">{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in rows
    )
    link_html = (
        f"<p><a href=\"{esc(link)}\">Payment link</a></p>" if link else ""
    )
    html = (
        f"<html><body><h2>{esc(headline)}</h2>"
        f"<table>{html_rows}</table>{link_html}</body></html>"
    )
    return subject, text, html
