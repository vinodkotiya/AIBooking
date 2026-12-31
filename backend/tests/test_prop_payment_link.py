from hypothesis import given, settings, strategies as st

from app.domain.validation import validate_service_conditionals

# Feature: logo-hideprice-paylink, Property 8: Payment link conditional rules
# **Validates: Requirements 4.2, 4.3, 4.4, 4.5**

_links = st.one_of(
    st.none(),
    st.just(""),
    st.builds(lambda s: "http://" + s, st.from_regex(r"[a-z]{1,10}\.example/[a-z]{0,5}", fullmatch=True)),
    st.builds(lambda s: "https://" + s, st.from_regex(r"[a-z]{1,10}\.example/[a-z]{0,5}", fullmatch=True)),
    st.builds(lambda s: "ftp://" + s, st.from_regex(r"[a-z]{1,10}\.example/[a-z]{0,5}", fullmatch=True)),
    st.text(max_size=20),
)


def _accepted(booking_type, link):
    try:
        validate_service_conditionals(
            booking_type=booking_type,
            session_type="online",
            payment_url=link,
            meeting_link="https://m.example/x",
            location=None,
        )
        return True
    except ValueError:
        return False


@settings(max_examples=200, deadline=None)
@given(st.sampled_from(["free", "prepay"]), _links)
def test_payment_link_conditional_rules(booking_type, link):
    https = bool(link) and link.startswith("https://") and len(link) > len("https://") and link == link.strip()
    empty = link is None or link.strip() == ""
    ok = _accepted(booking_type, link)
    if https:
        assert ok
    elif empty:
        assert ok == (booking_type == "free")
    else:
        assert not ok
