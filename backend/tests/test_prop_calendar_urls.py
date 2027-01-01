"""Feature: manage-booking-emails, Property 13: Calendar URL round trip.

**Validates: Requirements 7.1, 7.2**
"""

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from hypothesis import given, settings, strategies as st

from app.email.links import CalendarEvent, google_calendar_url, outlook_calendar_url

TEXT = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=80)
ZONES = st.sampled_from(
    [timezone.utc, ZoneInfo("America/Vancouver"), ZoneInfo("Asia/Kolkata"), ZoneInfo("Europe/Berlin")]
)


@st.composite
def events(draw):
    tz = draw(ZONES)
    start = draw(st.datetimes(min_value=datetime(2001, 1, 1), max_value=datetime(2090, 1, 1))).replace(
        microsecond=0, tzinfo=tz
    )
    end = start + timedelta(minutes=draw(st.integers(1, 600)))
    return CalendarEvent(
        title=draw(TEXT), start=start, end=end, location=draw(TEXT), description=draw(TEXT)
    )


def _q(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query, keep_blank_values=True).items()}


@settings(max_examples=100, deadline=None)
@given(events())
def test_google_url_round_trip(ev):
    url = google_calendar_url(ev)
    p = urlparse(url)
    assert (p.scheme, p.netloc, p.path) == ("https", "calendar.google.com", "/calendar/render")
    q = _q(url)
    assert q["action"] == "TEMPLATE"
    assert q["text"] == ev.title
    assert q["details"] == ev.description
    assert q["location"] == ev.location
    s, e = q["dates"].split("/")
    fmt = "%Y%m%dT%H%M%SZ"
    assert datetime.strptime(s, fmt).replace(tzinfo=timezone.utc) == ev.start
    assert datetime.strptime(e, fmt).replace(tzinfo=timezone.utc) == ev.end


@settings(max_examples=100, deadline=None)
@given(events())
def test_outlook_url_round_trip(ev):
    url = outlook_calendar_url(ev)
    p = urlparse(url)
    assert (p.scheme, p.netloc, p.path) == ("https", "outlook.live.com", "/calendar/0/deeplink/compose")
    q = _q(url)
    assert q["path"] == "/calendar/action/compose"
    assert q["subject"] == ev.title
    assert q["body"] == ev.description
    assert q["location"] == ev.location
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    assert datetime.strptime(q["startdt"], fmt).replace(tzinfo=timezone.utc) == ev.start
    assert datetime.strptime(q["enddt"], fmt).replace(tzinfo=timezone.utc) == ev.end
