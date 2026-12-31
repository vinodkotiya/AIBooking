"""Property 8: Booking form validation (backend side).

Feature: multi-tenant-booking-mvp, Property 8: Booking form validation
**Validates: Requirements 5.2, 5.3**

The POST route does not exist yet, so the model is validated directly; a
``ValidationError`` is what the route maps to HTTP 422.
"""
from datetime import datetime, timezone

import pytest
from bson import ObjectId
from hypothesis import given, settings, strategies as st
from pydantic import ValidationError

from app.domain.models import BookingIn

# Ordinary whitespace only: Python str.strip() and JS trim() differ on exotic
# whitespace (\x1c-\x1f, \x85, \ufeff), so those are excluded from the shared oracle.
_text = st.text(alphabet="abcXYZ019 \t\n+-().,é", max_size=12)
_blank = st.text(alphabet=" \t\n", max_size=4)
_field = st.one_of(_text, _blank)

_label = st.from_regex(r"[a-z][a-z0-9]{0,8}", fullmatch=True)
_valid_email = st.builds(
    lambda local, labels, tld: f"{local}@{'.'.join(labels)}.{tld}",
    st.from_regex(r"[a-z0-9]{1,10}", fullmatch=True),
    st.lists(_label, min_size=1, max_size=2),
    st.sampled_from(["com", "org", "net", "io"]),
)
_invalid_email = st.one_of(
    st.just(""),
    st.sampled_from(
        ["plain", "a@b", "@b.com", "a@", "a b@c.com", "a@@b.com", "a@b..com", "a@.com"]
    ),
    st.from_regex(r"[a-z0-9]{1,10}", fullmatch=True),
)
_email = st.one_of(
    _valid_email.map(lambda e: (e, True)),
    _invalid_email.map(lambda e: (e, False)),
)


@settings(max_examples=200, deadline=None)
@given(name=_field, email=_email, phone=_field)
def test_property_8_booking_form_validation(name, email, phone):
    addr, email_ok = email
    expected = name.strip() != "" and email_ok and phone.strip() != ""
    payload = {
        "provider_id": str(ObjectId()),
        "service_id": str(ObjectId()),
        "start_datetime": datetime(2030, 1, 1, 10, 0, tzinfo=timezone.utc),
        "duration": 30,
        "customer_name": name,
        "customer_email": addr,
        "customer_phone": phone,
    }
    if expected:
        BookingIn(**payload)
        return
    with pytest.raises(ValidationError) as exc:
        BookingIn(**payload)
    failing = {e["loc"][0] for e in exc.value.errors()}
    want = set()
    if name.strip() == "":
        want.add("customer_name")
    if not email_ok:
        want.add("customer_email")
    if phone.strip() == "":
        want.add("customer_phone")
    assert failing == want
