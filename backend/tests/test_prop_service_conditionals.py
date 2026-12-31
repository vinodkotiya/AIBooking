"""Property test for conditional service fields."""
from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.domain.models import ServiceIn

payment_urls = st.one_of(
    st.none(),
    st.just(""),
    st.just("   "),
    st.just("http://pay.example.com/x"),
    st.just("ftp://pay.example.com"),
    st.just("https://"),
    st.just("not a url"),
    st.builds(lambda h, p: f"https://{h}.example.com/{p}",
              st.text("abcdefghij", min_size=1, max_size=8),
              st.text("abc123", max_size=6)),
)
texts = st.one_of(
    st.none(), st.just(""), st.just("   "), st.just("\t\n"),
    st.text(st.characters(min_codepoint=33, max_codepoint=126), min_size=1, max_size=20),
)


def _is_https(u):
    return bool(u) and u.startswith("https://") and len(u) > len("https://") and u != "https://"


# Feature: provider-services-pricing, Property 9: Conditional service fields
# **Validates: Requirements 5.8, 5.9, 5.10**
@settings(max_examples=200, deadline=None)
@given(
    booking_type=st.sampled_from(["free", "prepay"]),
    session_type=st.sampled_from(["in_person", "online"]),
    payment_url=payment_urls,
    meeting_link=texts,
    location=texts,
)
def test_property_9_conditional_service_fields(booking_type, session_type, payment_url, meeting_link, location):
    expected = True
    if booking_type == "prepay" and not _is_https(payment_url):
        expected = False
    # logo-hideprice-paylink Req 4.5: any non-empty payment_url must be https
    if payment_url and payment_url.strip() and not _is_https(payment_url):
        expected = False
    if session_type == "online" and not (meeting_link and meeting_link.strip()):
        expected = False
    if session_type == "in_person" and not (location and location.strip()):
        expected = False

    try:
        ServiceIn(
            provider_id=ObjectId(),
            name="Svc",
            booking_type=booking_type,
            session_type=session_type,
            payment_url=payment_url,
            meeting_link=meeting_link,
            location=location,
            duration_prices=[{"duration_minutes": 30, "price": "10"}],
        )
        accepted = True
    except ValueError:  # pydantic ValidationError subclasses ValueError
        accepted = False
    assert accepted == expected
