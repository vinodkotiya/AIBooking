"""Feature: manage-booking-emails, Property 5: Cutoff rule and reason precedence.

**Validates: Requirements 9.5, 9.6**
"""

from datetime import datetime, timedelta, timezone

from hypothesis import given, settings, strategies as st

from app.domain.manage_rules import booking_ref, evaluate, mask_email

NOW = datetime(2026, 1, 20, 12, 0, tzinfo=timezone.utc)
STATUSES = ["pending", "confirmed", "cancelled", "completed", "no_show", "other"]


@settings(max_examples=200)
@given(
    status=st.sampled_from(STATUSES),
    cutoff=st.integers(min_value=0, max_value=720),
    offset_s=st.integers(min_value=-3 * 86400, max_value=40 * 86400),
    service_ok=st.booleans(),
)
def test_property_5_cutoff_rule_and_reason(status, cutoff, offset_s, service_ok):
    start = NOW + timedelta(seconds=offset_s)
    s = evaluate(status, start, cutoff, NOW, service_ok)
    live = status in ("pending", "confirmed")
    if offset_s <= 0 and live:
        # started already: precedence says "past" (design: past before cutoff)
        assert (s.can_cancel, s.can_reschedule, s.reason) == (False, False, "past")
        return
    within = NOW + timedelta(hours=cutoff) <= start
    assert s.can_cancel == (live and within)
    assert s.can_reschedule == (live and within and service_ok)
    if not live:
        assert s.reason == "cancelled"
    elif offset_s <= 0:
        assert s.reason == "past"
    elif not within:
        assert s.reason == "cutoff"
    elif not service_ok:
        assert s.reason == "unavailable"
    else:
        assert s.reason is None


@settings(max_examples=100)
@given(cutoff=st.integers(min_value=1, max_value=720), service_ok=st.booleans())
def test_start_exactly_at_cutoff_is_allowed(cutoff, service_ok):
    start = NOW + timedelta(hours=cutoff)
    s = evaluate("confirmed", start, cutoff, NOW, service_ok)
    assert s.can_cancel is True
    assert s.can_reschedule is service_ok
    one_sec_less = evaluate("confirmed", start - timedelta(seconds=1), cutoff, NOW, True)
    assert (one_sec_less.can_cancel, one_sec_less.reason) == (False, "cutoff")


@settings(max_examples=100)
@given(st.text(alphabet="0123456789abcdef", min_size=0, max_size=40))
def test_booking_ref_is_last_8_upper(bid):
    ref = booking_ref(bid)
    assert ref == bid[-8:].upper()
    assert len(ref) <= 8


def test_booking_ref_example():
    assert booking_ref("65a1b2c3d4e5f60718293a4b") == "18293A4B"


def test_mask_email_examples():
    assert mask_email("jane@gmail.com") == "j***@gmail.com"
    assert mask_email("a@b.co") == "a***@b.co"
    assert mask_email("") == "***"


@settings(max_examples=100)
@given(
    local=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789._", min_size=1, max_size=20),
    domain=st.from_regex(r"[a-z]{1,10}\.[a-z]{2,4}", fullmatch=True),
)
def test_mask_email_property(local, domain):
    assert mask_email(f"{local}@{domain}") == f"{local[0]}***@{domain}"
