"""Property tests for app.email.templates.

Feature: booking-email-order-counter
"""

from __future__ import annotations

import dataclasses
import html as _html
from datetime import datetime
from decimal import Decimal

from hypothesis import given, settings, strategies as st

from datetime import timedelta

from app.email.formatting import clock, long_date
from app.email.templates import (
    BookingEmailData,
    format_price,
    render_booking_email,
    safe_text,
)

AUDIENCES = ["customer", "provider", "admin"]
EVENTS = ["created", "confirmed", "cancelled", "reminder", "rescheduled"]
STATUSES = ["pending", "confirmed", "cancelled"]

_PLAIN = st.text(
    alphabet=st.characters(min_codepoint=ord("a"), max_codepoint=ord("z")),
    min_size=3,
    max_size=12,
)
# Names with HTML-special characters and line breaks mixed in.
_NASTY = st.text(
    alphabet=st.sampled_from(list("abcXYZ &<>\"'\r\n\t")), min_size=1, max_size=20
)
_PRICES = st.decimals(
    min_value=Decimal("0"), max_value=Decimal("99999"), places=2, allow_nan=False
)
_STARTS = st.datetimes(min_value=datetime(2024, 1, 1), max_value=datetime(2035, 12, 31))
_URLS = st.sampled_from(
    [
        "https://pay.example.com/abc?x=1&y=2",
        "http://pay.example.com/abc",
        "javascript:alert(1)",
        "ftp://example.com/x",
        "not a url",
        "",
        None,
    ]
)

PBT = settings(max_examples=100, deadline=None)


@st.composite
def booking_data(draw, names=_PLAIN, **overrides):
    values = dict(
        event=draw(st.sampled_from(EVENTS)),
        tenant_name=draw(names),
        service_name=draw(names),
        provider_name=draw(names),
        customer_name=draw(names),
        start_local=draw(_STARTS),
        timezone_name=draw(st.sampled_from(["America/Toronto", "UTC", "Europe/Paris"])),
        duration_minutes=draw(st.integers(min_value=5, max_value=480)),
        status=draw(st.sampled_from(STATUSES)),
        price=draw(st.one_of(st.none(), _PRICES)),
        currency=draw(st.sampled_from(["CAD", "USD", "EUR"])),
        hide_price=draw(st.booleans()),
        payment_url=draw(_URLS),
    )
    values.update(overrides)
    return BookingEmailData(**values)


@given(s=st.text(max_size=60), data=booking_data(names=_NASTY), aud=st.sampled_from(AUDIENCES))
@PBT
def test_property_1_safe_text_removes_line_breaks(s, data, aud):
    """Feature: booking-email-order-counter, Property 1: Safe_Text removes line breaks

    **Validates: Requirements 2.12**
    """
    out = safe_text(s)
    assert "\r" not in out and "\n" not in out
    subject, _, _ = render_booking_email(data, aud)
    assert "\r" not in subject and "\n" not in subject


@given(data=booking_data(names=_NASTY), aud=st.sampled_from(AUDIENCES))
@PBT
def test_property_2_html_escaping(data, aud):
    """Feature: booking-email-order-counter, Property 2: HTML escaping

    **Validates: Requirements 2.13**
    """
    _, text, body = render_booking_email(data, aud)
    parts = data.customer_name.split()
    first = parts[0] if parts else data.customer_name
    customer_part = first if aud == "customer" else data.customer_name
    for value in (data.tenant_name, data.service_name, data.provider_name, customer_part):
        assert _html.escape(value, quote=True) in body
        assert value in text
    # Raw special characters only appear as template markup: strip tags, check no < > left.
    import re

    stripped = re.sub(r"<[^<>]*>", "", body.replace("&lt;", "").replace("&gt;", ""))
    assert "<" not in stripped and ">" not in stripped
    assert "<script" not in body


@given(data=booking_data(), aud=st.sampled_from(AUDIENCES))
@PBT
def test_property_3_content_completeness_and_price_format(data, aud):
    """Feature: booking-email-order-counter, Property 3: Email content completeness and price format

    **Validates: Requirements 2.1, 2.2, 2.3**
    """
    _, text, body = render_booking_email(data, aud)
    start = data.start_local
    end = start + timedelta(minutes=data.duration_minutes)
    customer_part = data.customer_name if aud != "customer" else f"Hi {data.customer_name}"
    for out in (text, body):
        for value in (
            data.tenant_name,
            data.service_name,
            data.provider_name,
            customer_part,
            long_date(start),
            clock(start),
            clock(end),
        ):
            assert value in out
    shows_real_price = data.price is not None and not (aud == "customer" and data.hide_price)
    if shows_real_price:
        formatted = format_price(data.price, data.currency)
        number, code = formatted.split(" ")
        assert code == data.currency
        assert len(number.split(".")[1]) == 2
        assert formatted in text and formatted in body


@given(data=booking_data(hide_price=True), price=_PRICES)
@PBT
def test_property_4_hidden_price_never_reaches_customer(data, price):
    """Feature: booking-email-order-counter, Property 4: Hidden price never reaches the customer

    **Validates: Requirements 2.4, 2.5**
    """
    data = dataclasses.replace(data, price=price)
    formatted = format_price(data.price, data.currency)
    subject, text, body = render_booking_email(data, "customer")
    for out in (subject, text, body):
        assert formatted not in out
    assert "Price on request" not in text and "Price on request" not in body
    for aud in ("admin", "provider"):
        _, t, h = render_booking_email(data, aud)
        assert formatted in t and formatted in h


@given(data=booking_data(), aud=st.sampled_from(AUDIENCES))
@PBT
def test_property_5_event_and_status_wording(data, aud):
    """Feature: booking-email-order-counter, Property 5: Event and status wording

    **Validates: Requirements 2.6, 2.8, 2.9, 2.10, 2.11**
    """
    _, text, body = render_booking_email(data, aud)
    if data.event == "cancelled":
        expected = "Your booking was cancelled"
    elif data.event == "rescheduled":
        expected = "Your booking was rescheduled"
    elif data.event == "reminder":
        expected = "Reminder: your upcoming booking"
    elif data.event == "created" and data.status == "pending":
        expected = "We received your booking"
    else:
        expected = "Your booking is confirmed"
    assert expected in text and expected in body
    label = {"pending": "Pending payment", "confirmed": "Confirmed", "cancelled": "Cancelled"}[data.status]
    assert f"Status: {label}" in text


@given(data=booking_data(), aud=st.sampled_from(AUDIENCES))
@PBT
def test_property_6_payment_link_rules(data, aud):
    """Feature: booking-email-order-counter, Property 6: Payment link rules

    **Validates: Requirements 2.7, 2.14**
    """
    _, text, body = render_booking_email(data, aud)
    url = data.payment_url
    is_https = bool(url) and url.startswith("https://")
    should_have = aud == "customer" and data.status == "pending" and is_https
    if should_have:
        assert url in text
        assert _html.escape(url, quote=True) in body
    else:
        if url:
            assert url not in text
            assert _html.escape(url, quote=True) not in body
        assert "Payment link" not in text

