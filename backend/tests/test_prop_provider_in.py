"""Property test for ProviderIn validation.

Feature: provider-services-pricing, Property 4: Provider input validation
"""
from hypothesis import given, settings, strategies as st
from pydantic import ValidationError

from app.domain.models import ProviderIn

# Mix of arbitrary text and whitespace-only/padded strings.
# Control chars (e.g. \x1f) are excluded: str.strip() treats \x1c-\x1f as
# whitespace but pydantic's strip_whitespace does not.
_chars = st.characters(blacklist_categories=("Cs", "Cc"))
_text = st.text(alphabet=_chars, max_size=40)
_names = st.one_of(
    _text,
    st.text(alphabet=" \t\n", max_size=5),
    st.builds(lambda a, b, c: a + b + c, st.text(alphabet=" \t", max_size=3), st.text(alphabet=_chars, min_size=1, max_size=10), st.text(alphabet=" \t", max_size=3)),
)
_buffers = st.integers(min_value=-1000, max_value=1000)


# Feature: provider-services-pricing, Property 4: Provider input validation
# **Validates: Requirements 2.1, 2.3**
@settings(max_examples=200, deadline=None)
@given(name=_names, buffer_minutes=_buffers)
def test_provider_in_accepts_iff_name_nonblank_and_buffer_nonnegative(name, buffer_minutes):
    expected = bool(name.strip()) and buffer_minutes >= 0
    try:
        ProviderIn(name=name, buffer_minutes=buffer_minutes)
        accepted = True
    except ValidationError:
        accepted = False
    assert accepted == expected
