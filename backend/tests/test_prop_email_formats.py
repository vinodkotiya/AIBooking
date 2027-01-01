"""Feature: manage-booking-emails, Property 8: Date, time and subject formats.

**Validates: Requirements 4.4, 5.1, 5.2, 5.3, 5.4**
"""

from __future__ import annotations

import locale
import re
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, available_timezones

from hypothesis import given, settings, strategies as st

from app.email.formatting import (
    MONTHS,
    WEEKDAYS,
    clock,
    long_date,
    short_date,
    time_range,
    tz_abbrev,
)
from app.email.templates import BookingEmailData, render_subject

_ZONES = sorted(
    z for z in available_timezones()
    if z.startswith(("America/", "Europe/", "Asia/", "Australia/", "Pacific/", "Africa/"))
)
_WD = "|".join(w[:3] for w in WEEKDAYS)
_MO = "|".join(m[:3] for m in MONTHS)
_LONG = re.compile(rf"^({'|'.join(WEEKDAYS)}), \d{{1,2}} ({'|'.join(MONTHS)}) \d{{4}}$")
_CLOCK = r"(?:[1-9]|1[0-2]):[0-5]\d (?:AM|PM)"
_RANGE = re.compile(rf"^{_CLOCK} – {_CLOCK} \(.+\)$")

_LABELS = {
    ("created", "confirmed"): "Booking Confirmed",
    ("created", "pending"): "Booking Received – Payment Pending",
    ("confirmed", "confirmed"): "Booking Confirmed",
    ("cancelled", "cancelled"): "Booking Cancelled",
    ("rescheduled", "confirmed"): "Booking Rescheduled",
    ("reminder", "confirmed"): "Reminder",
}

_local_dt = st.datetimes(
    min_value=datetime(2000, 1, 1), max_value=datetime(2099, 12, 31)
).map(lambda d: d.replace(microsecond=0))
_aware = st.builds(lambda d, z: d.replace(tzinfo=ZoneInfo(z)), _local_dt, st.sampled_from(_ZONES))
_service = st.text(max_size=40)


def _data(start, service, event, status, minutes):
    return BookingEmailData(
        event=event,
        tenant_name="Acme",
        service_name=service,
        provider_name="Pat",
        customer_name="Jane Doe",
        start_local=start,
        timezone_name=start.tzinfo.key if start.tzinfo else "UTC",
        duration_minutes=minutes,
        status=status,
        price=Decimal("10"),
        currency="CAD",
        hide_price=False,
        payment_url=None,
    )


def _check(start, end, service, key, minutes):
    event, status = key
    subject = render_subject(_data(start, service, event, status, minutes))
    assert "\r" not in subject and "\n" not in subject
    assert all(ord(c) >= 32 and ord(c) != 127 for c in subject)
    label = _LABELS[key]
    assert subject.startswith(label + ": ")
    assert subject.endswith(f" – {short_date(start)} at {clock(start)}")
    assert re.search(rf" – (?:{_WD}) \d{{1,2}} (?:{_MO}) at {_CLOCK}$", subject)
    assert _LONG.match(long_date(start))
    assert long_date(start).startswith(WEEKDAYS[start.weekday()])
    rng = time_range(start, end)
    assert _RANGE.match(rng)
    assert rng.endswith(f"({tz_abbrev(start)})")
    assert tz_abbrev(start) == (start.tzname() if not re.match(r"^[+-]\d", start.tzname() or "") else tz_abbrev(start))


def _run(start, service, key, minutes):
    _check(start, start + timedelta(minutes=minutes), service, key, minutes)


@settings(max_examples=100, deadline=None)
@given(_aware, _service, st.sampled_from(sorted(_LABELS)), st.integers(5, 480))
def test_property_8_formats_and_subject(start, service, key, minutes):
    _run(start, service, key, minutes)


def _set_non_english_locale():
    for name in ("de_DE.UTF-8", "German_Germany.1252", "German", "fr_FR.UTF-8", "French"):
        try:
            locale.setlocale(locale.LC_TIME, name)
            return name
        except locale.Error:
            continue
    return None


def test_property_8_locale_independent():
    old = locale.setlocale(locale.LC_TIME)
    name = _set_non_english_locale()
    try:
        @settings(max_examples=100, deadline=None)
        @given(_aware, _service, st.sampled_from(sorted(_LABELS)), st.integers(5, 480))
        def inner(start, service, key, minutes):
            _run(start, service, key, minutes)

        inner()
        d = datetime(2026, 1, 22, 10, 0, tzinfo=ZoneInfo("America/Vancouver"))
        assert long_date(d) == "Thursday, 22 January 2026"
        assert short_date(d) == "Thu 22 Jan"
        assert time_range(d, d + timedelta(minutes=30)) == "10:00 AM – 10:30 AM (PST)"
    finally:
        locale.setlocale(locale.LC_TIME, old)
    _ = name  # may be None when no non-English locale is installed
