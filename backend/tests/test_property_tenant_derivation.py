"""Feature: self-service-signin, Property 5: Tenant name and timezone derivation

**Validates: Requirements 6.4, 6.5, 6.6, 6.7**
"""
from __future__ import annotations

from zoneinfo import available_timezones

from hypothesis import given, settings, strategies as st

from app.auth.identity import Identity
from app.tenancy.onboarding import derive_tenant_name, resolve_timezone

_SETTINGS = settings(max_examples=100, deadline=None)

_ZONES = sorted(available_timezones())
_VALID = set(_ZONES)

_text = st.text(max_size=250)
_blank_or_none = st.one_of(
    st.none(),
    st.text(alphabet=st.sampled_from(" \t\n\r\u00a0\u2003"), max_size=10),
)
_non_blank_name = _text.filter(lambda s: s.strip() != "")
_email = st.one_of(_text, st.builds(lambda a, b: f"{a}@{b}", _text, _text))


@_SETTINGS
@given(name=_non_blank_name, email=_email)
def test_name_uses_display_name_when_non_blank(name, email):
    result = derive_tenant_name(Identity(oid="o", email=email, name=name))
    expected = name.strip()[:100].rstrip()
    assert result == expected
    assert 0 < len(result) <= 100


@_SETTINGS
@given(name=_blank_or_none, email=_email)
def test_name_falls_back_to_email_local_part(name, email):
    result = derive_tenant_name(Identity(oid="o", email=email, name=name))
    local = email.split("@", 1)[0].strip()[:100]
    assert result == (local or "business")
    assert 0 < len(result) <= 100


@_SETTINGS
@given(tz=st.sampled_from(_ZONES))
def test_valid_iana_timezone_is_kept(tz):
    assert resolve_timezone(tz) == tz


@_SETTINGS
@given(tz=st.one_of(st.none(), _text, st.text(alphabet="/_-+AaBbCc012 .", max_size=40)))
def test_other_timezone_input_resolves_to_utc(tz):
    expected = tz if tz in _VALID else "UTC"
    assert resolve_timezone(tz) == expected
