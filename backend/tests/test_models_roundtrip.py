"""Feature: multi-tenant-booking-mvp, Property 25: Document serialization round trip\nFeature: deploy-and-onboarding, Property 10: Codec round trip\n\n**Validates: Requirements 1.1, 8.1, 15.2, 15.3**
"""
from datetime import date, datetime, time, timezone
from decimal import Decimal

import json
from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.domain.models import (
    AvailabilityEntry,
    Booking,
    Provider,
    Service,
    Tenant,
    UserRecord,
    WeeklyWindowModel,
)

SETTINGS = settings(max_examples=100, deadline=None)

oids = st.builds(ObjectId)
words = st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ", min_size=1, max_size=20).map(
    str.strip
).filter(bool)
slugs = st.from_regex(r"[a-z0-9]+(-[a-z0-9]+)*", fullmatch=True).filter(lambda s: len(s) <= 40)
tzs = st.sampled_from(["UTC", "Europe/London", "America/New_York", "Asia/Kolkata", "Australia/Sydney"])
emails = st.builds(
    lambda u, d: f"{u}@{d}.com",
    st.from_regex(r"[a-z0-9]{1,10}", fullmatch=True),
    st.from_regex(r"[a-z]{2,10}", fullmatch=True),
)
utc_datetimes = st.datetimes(
    min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1)
).map(lambda d: d.replace(tzinfo=timezone.utc))
times = st.times().map(lambda t: t.replace(microsecond=0))
dates = st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 1, 1))
prices = st.decimals(min_value=0, max_value=100000, places=2)
https_urls = st.from_regex(r"https://[a-z]{3,10}\.com/[a-z0-9]{0,10}", fullmatch=True)


def roundtrip(obj):
    """Serialize to the Cosmos item, pass through JSON, and parse back."""
    doc = obj.to_document()
    stored = json.loads(json.dumps(doc))
    return type(obj).from_document(stored)


@st.composite
def weekly_windows(draw):
    a, b = sorted(draw(st.tuples(times, times)))
    if a == b:
        a, b = time(8, 0), time(17, 0)
    return WeeklyWindowModel(weekday=draw(st.integers(0, 6)), start=a, end=b)


@st.composite
def services(draw):
    price = draw(prices)
    booking_type = "free" if price == 0 else draw(st.sampled_from(["free", "prepay"]))
    session_type = draw(st.sampled_from(["in_person", "online"]))
    return Service(
        id=draw(oids),
        tenant_id=draw(oids),
        name=draw(words),
        description=draw(st.text(max_size=30)),
        image_url=draw(st.none() | https_urls),
        durations=draw(st.lists(st.sampled_from([15, 30, 45, 60]), min_size=1, max_size=4, unique=True)),
        buffer_minutes=draw(st.integers(0, 60)),
        price=price,
        booking_type=booking_type,
        session_type=session_type,
        meeting_link=draw(https_urls) if session_type == "online" else None,
        location=draw(words) if session_type == "in_person" else None,
        payment_url=draw(https_urls) if booking_type == "prepay" else None,
        provider_id=draw(st.none() | oids),
        weekly_hours=draw(st.lists(weekly_windows(), max_size=3)),
        active=draw(st.booleans()),
    )


@SETTINGS
@given(id_=oids, name=words, slug=slugs, tz=tzs)
def test_tenant_roundtrip(id_, name, slug, tz):
    t = Tenant(id=id_, name=name, tenant_slug=slug, timezone=tz)
    doc = t.to_document()
    assert {"id", "tenant_id", "name", "tenant_slug", "timezone"} <= doc.keys()
    assert roundtrip(t) == t


@SETTINGS
@given(id_=oids, tid=oids, oid=st.none() | words, email=emails)
def test_user_roundtrip(id_, tid, oid, email):
    u = UserRecord(id=id_, tenant_id=tid, oid=oid, email=email)
    doc = u.to_document()
    assert {"id", "tenant_id", "email", "role"} <= doc.keys()
    assert roundtrip(u) == u


@SETTINGS
@given(svc=services())
def test_service_roundtrip(svc):
    doc = svc.to_document()
    assert {"id", "tenant_id", "kind", "name", "durations", "price", "active"} <= doc.keys()
    assert roundtrip(svc) == svc


@SETTINGS
@given(id_=oids, tid=oids, name=words, windows=st.lists(weekly_windows(), max_size=3))
def test_provider_roundtrip(id_, tid, name, windows):
    p = Provider(id=id_, tenant_id=tid, name=name, weekly_hours=windows)
    assert p.to_document()["kind"] == "provider"
    assert roundtrip(p) == p


@SETTINGS
@given(
    id_=oids,
    tid=oids,
    sid=oids,
    rid=oids,
    name=words,
    email=emails,
    phone=words,
    start=utc_datetimes,
    created=utc_datetimes,
    duration=st.sampled_from([15, 30, 45, 60]),
    status=st.sampled_from(["confirmed", "cancelled", "pending"]),
    pay=st.none() | https_urls,
)
def test_booking_roundtrip(id_, tid, sid, rid, name, email, phone, start, created, duration, status, pay):
    from datetime import timedelta

    end = start + timedelta(minutes=duration)
    b = Booking(
        id=id_, tenant_id=tid, service_id=sid, resource_id=rid,
        customer_name=name, customer_email=email, customer_phone=phone,
        start_datetime=start, end_datetime=end, buffer_end_datetime=end,
        status=status, payment_url=pay, created_at=created,
    )
    doc = b.to_document()
    assert {"id", "tenant_id", "service_id", "start_datetime", "end_datetime", "status", "created_at"} <= doc.keys()
    assert roundtrip(b) == b


@SETTINGS
@given(
    id_=oids,
    tid=oids,
    ref=oids,
    use_service=st.booleans(),
    day=dates,
    window=st.tuples(times, times).map(sorted).filter(lambda w: w[0] < w[1]),
    kind=st.sampled_from(["blocked", "available"]),
)
def test_availability_roundtrip(id_, tid, ref, use_service, day, window, kind):
    e = AvailabilityEntry(
        id=id_, tenant_id=tid,
        service_id=ref if use_service else None,
        provider_id=None if use_service else ref,
        date=day, start_time=window[0], end_time=window[1], type=kind,
    )
    assert {"id", "tenant_id", "date", "start_time", "end_time", "type"} <= e.to_document().keys()
    assert roundtrip(e) == e


@SETTINGS
@given(a=utc_datetimes, b=utc_datetimes)
def test_datetime_encoding_preserves_order(a, b):
    from app.repo.codec import encode_datetime

    assert (encode_datetime(a) < encode_datetime(b)) == (a < b)
