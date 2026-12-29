"""Property tests for app.domain.timeutil."""
from datetime import date, time

from hypothesis import given, settings, strategies as st

from app.domain.timeutil import get_zone, local_to_utc, utc_to_local

TIMEZONES = [
    "UTC", "America/New_York", "America/Los_Angeles", "Europe/London",
    "Europe/Berlin", "Asia/Kolkata", "Asia/Tokyo", "Australia/Sydney",
    "Australia/Lord_Howe", "Pacific/Auckland", "America/St_Johns",
    "Africa/Cairo", "America/Sao_Paulo", "Asia/Kathmandu",
]


@settings(max_examples=300, deadline=None)
@given(
    tz_name=st.sampled_from(TIMEZONES),
    d=st.dates(min_value=date(2000, 1, 2), max_value=date(2060, 12, 30)),
    t=st.times(),
)
def test_utc_local_round_trip(tz_name, d, t):
    """Feature: multi-tenant-booking-mvp, Property 24: UTC and local time round trip

    **Validates: Requirements 14.3, 14.4**
    """
    tz = get_zone(tz_name)
    utc_dt = local_to_utc(d, t, tz)
    if utc_dt is None:
        return  # nonexistent local time (DST gap) is out of scope
    back = utc_to_local(utc_dt, tz)
    assert back.date() == d
    assert back.time() == t
    assert utc_dt.utcoffset().total_seconds() == 0
