"""Property tests for booking email templates (manage-booking-emails, properties 9-11)."""

from __future__ import annotations

import html as htmllib
from datetime import datetime, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from urllib.parse import quote

from hypothesis import given, settings
from hypothesis import strategies as st

from app.email.formatting import long_date, time_range
from app.email.links import map_url
from app.email.templates import (
    BookingEmailData,
    ManageLinkItem,
    _localize,
    format_price,
    render_booking_email,
    render_manage_links_email,
)

SETTINGS = settings(max_examples=100, deadline=None)

WORD = st.from_regex(r"[A-Z][a-z]{1,8}", fullmatch=True)
NAME = st.from_regex(r"[A-Z][a-z]{1,8}( [A-Z][a-z]{1,8}){0,2}", fullmatch=True)
TZS = st.sampled_from(
    ["America/Vancouver", "America/New_York", "Europe/London", "Asia/Kolkata", "UTC", "Australia/Sydney"]
)
STARTS = st.datetimes(min_value=datetime(2020, 1, 1), max_value=datetime(2035, 12, 31))
EVENTS = st.sampled_from(["created", "confirmed", "cancelled", "reminder", "rescheduled"])
STATUSES = st.sampled_from(["pending", "confirmed", "cancelled"])
AUDIENCES = st.sampled_from(["customer", "provider", "admin"])
SLUG = st.from_regex(r"[a-z0-9]{3,12}", fullmatch=True)
TOKEN = st.from_regex(r"[A-Za-z0-9_-]{43}", fullmatch=True)
REF = st.from_regex(r"[A-Z0-9]{8}", fullmatch=True)
PHONE = st.from_regex(r"\+1 604 555 0[0-9]{3}", fullmatch=True)
EMAIL = st.from_regex(r"[a-z]{3,8}@[a-z]{3,8}\.com", fullmatch=True)
OPT_PHONE = st.one_of(st.none(), PHONE)
OPT_EMAIL = st.one_of(st.none(), EMAIL)
ADDRESS = st.from_regex(r"[0-9]{1,4} [A-Z][a-z]{2,8} Street, [A-Z][a-z]{3,8}", fullmatch=True)


@st.composite
def booking_data(draw, **over):
    start = draw(STARTS)
    tz = draw(TZS)
    dur = draw(st.sampled_from([15, 30, 45, 60, 90]))
    session = draw(st.sampled_from(["in_person", "online"]))
    base = dict(
        event=draw(EVENTS),
        tenant_name=draw(NAME),
        service_name=draw(NAME),
        provider_name=draw(NAME),
        customer_name=draw(NAME),
        start_local=start,
        timezone_name=tz,
        duration_minutes=dur,
        status=draw(STATUSES),
        price=draw(st.one_of(st.none(), st.integers(1, 99999).map(lambda c: Decimal(c) / 100))),
        currency="CAD",
        hide_price=draw(st.booleans()),
        payment_url=draw(st.one_of(st.none(), SLUG.map(lambda s: f"https://pay.example.com/{s}"))),
        customer_email=draw(EMAIL),
        customer_phone=draw(PHONE),
        end_local=start + timedelta(minutes=dur),
        session_type=session,
        location=draw(ADDRESS) if session == "in_person" else "",
        meeting_link=draw(SLUG.map(lambda s: f"https://meet.example.com/{s}")) if session == "online" else None,
        booking_ref=draw(REF),
        business_phone=draw(OPT_PHONE),
        business_email=draw(OPT_EMAIL),
        slug=draw(SLUG),
    )
    base.update(over)
    return BookingEmailData(**base)


def _tail(token: str) -> dict:
    mu = f"https://booking.onekarma.ai/manage/{token}"
    return dict(
        manage_url=mu,
        calendar_links={
            "google": "https://calendar.google.com/calendar/render?action=TEMPLATE&text=Abc",
            "outlook": "https://outlook.live.com/calendar/0/deeplink/compose?path=%2Fcalendar&rp=x",
            "ics": f"{mu}?action=ics",
        },
    )


# Feature: manage-booking-emails, Property 9: Email content completeness
# **Validates: Requirements 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.10**
@SETTINGS
@given(data=booking_data(), audience=AUDIENCES)
def test_property_9_content_completeness(data, audience):
    _, text, html = render_booking_email(data, audience)
    start = _localize(data.start_local, data.timezone_name)
    end = _localize(data.end_local, data.timezone_name)
    status = {"pending": "Pending payment", "confirmed": "Confirmed", "cancelled": "Cancelled"}[data.status]
    for blob in (text, htmllib.unescape(html)):
        for needle in (
            data.service_name,
            data.provider_name,
            long_date(start),
            time_range(start, end),
            f"Status: {status}",
            data.booking_ref,
            data.tenant_name,
        ):
            assert needle in blob
    if audience == "customer":
        assert text.startswith(f"Hi {data.customer_name.split()[0]},")
        assert "Hi " in html

    # meeting link / address
    if data.session_type == "online":
        for blob in (text, html):
            assert (data.meeting_link in blob) == (data.status == "confirmed")
    else:
        assert data.location in text
        m = map_url(data.location)
        assert m and quote(data.location, safe="") in m
        assert m in text and m in htmllib.unescape(html)

    # price
    amount = format_price(data.price, data.currency) if data.price is not None else None
    if audience == "customer" and data.hide_price:
        assert "Price on request" not in text and "Price on request" not in html
        if amount:
            assert amount not in text and amount not in html
    elif amount:
        assert amount in text and amount in html
    else:
        assert "Price" not in text

    # footer contact lines
    assert (f"call us at {data.business_phone}" in text) == bool(data.business_phone)
    assert (f"Email: {data.business_email}" in text) == bool(data.business_email)
    assert (data.business_phone is not None and data.business_phone in html) == bool(data.business_phone)
    assert (f"Email: {data.business_email}" in html) == bool(data.business_email)


class _Collect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags: set[str] = set()
        self.urls: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        for k, v in attrs:
            if k in ("href", "src"):
                self.urls.append(v or "")


ALLOWED_TAGS = {
    "html", "head", "meta", "title", "body", "table", "tr", "td", "div", "p", "hr", "img", "a", "br", "strong",
}
NASTY = st.text(alphabet=list("<>\"&'bi/ =x"), min_size=1, max_size=20)
BAD_URL = st.sampled_from(["javascript:alert(1)", "http://evil.example.com/x", "ftp://x.example.com", "//x.example.com"])
GOOD_URL = SLUG.map(lambda s: f"https://cdn.example.com/{s}.png")


def _assert_safe(html: str, logo_ok: bool | None = None):
    p = _Collect()
    p.feed(html)
    assert p.tags <= ALLOWED_TAGS, p.tags - ALLOWED_TAGS
    for u in p.urls:
        assert u.startswith(("https://", "http://localhost", "http://127.0.0.1")), u
    if logo_ok is not None:
        assert ("img" in p.tags) == logo_ok


# Feature: manage-booking-emails, Property 10: Escaping and https-only URLs
# **Validates: Requirements 4.9, 4.11, 20.4, 20.5**
@SETTINGS
@given(
    base=booking_data(),
    names=st.tuples(NASTY, NASTY, NASTY, NASTY, NASTY),
    logo=st.one_of(st.none(), BAD_URL, GOOD_URL),
    bad_links=st.booleans(),
    bad_meet=BAD_URL,
    audience=AUDIENCES,
    token=TOKEN,
)
def test_property_10_escaping_and_https(base, names, logo, bad_links, bad_meet, audience, token):
    tenant, service, provider, customer, loc = names
    tail = _tail(token)
    if bad_links:
        tail = dict(
            manage_url="javascript:alert(1)",
            calendar_links={"google": bad_meet, "outlook": "http://evil.example.com", "ics": "ftp://x.example.com"},
        )
    data = BookingEmailData(
        **{
            **base.__dict__,
            "tenant_name": tenant,
            "service_name": service,
            "provider_name": provider,
            "customer_name": customer,
            "location": loc,
            "session_type": "in_person",
            "meeting_link": bad_meet,
            "logo_url": logo,
            "payment_url": bad_meet,
            "status": "pending",
            **tail,
        }
    )
    _, _, html = render_booking_email(data, audience)
    _assert_safe(html, logo_ok=bool(logo and logo.startswith("https://")))

    # online with a non-https meeting link must not produce an href either
    online = BookingEmailData(**{**data.__dict__, "session_type": "online", "status": "confirmed"})
    _, _, html2 = render_booking_email(online, audience)
    _assert_safe(html2)

    # manage-links email
    start = datetime(2030, 1, 1, 10, 0)
    item = ManageLinkItem(service, start, start + timedelta(minutes=30), bad_meet)
    _, _, html3 = render_manage_links_email(tenant, logo, None, None, [item])
    _assert_safe(html3, logo_ok=bool(logo and logo.startswith("https://")))


# Feature: manage-booking-emails, Property 11: Links by audience and event
# **Validates: Requirements 4.12, 4.13, 4.14, 4.15**
@SETTINGS
@given(data=booking_data(), audience=AUDIENCES, token=TOKEN)
def test_property_11_links_by_audience_and_event(data, audience, token):
    tail = _tail(token)
    data = BookingEmailData(**{**data.__dict__, **tail})
    _, text, html = render_booking_email(data, audience)
    mu = tail["manage_url"]
    cancelled = data.event == "cancelled" or data.status == "cancelled"
    again = f"{data.public_base_url}/book/{data.slug}"
    manage_like = [mu, "action=reschedule", "action=cancel", "action=ics", "calendar.google.com", "outlook.live.com"]

    if audience == "customer" and not cancelled:
        expected = [mu, f"{mu}?action=reschedule", f"{mu}?action=cancel", *tail["calendar_links"].values()]
        for u in expected:
            assert u in text
            assert htmllib.escape(u, quote=True) in html
        assert again not in text
    elif audience == "customer":
        for m in manage_like:
            assert m not in text and m not in html
        assert again in text and again in html
    else:
        for m in manage_like:
            assert m not in text and m not in html
        first = text.splitlines()[0]
        assert data.customer_name in first
        assert data.customer_email in first
        assert data.customer_phone in first

    pay = data.payment_url
    has_pay = audience == "customer" and data.status == "pending" and pay is not None
    if pay:
        assert (pay in text) == has_pay
        assert (htmllib.escape(pay, quote=True) in html) == has_pay
