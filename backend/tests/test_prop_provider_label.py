"""Feature: booking-cards-availability, Property 4: Provider label validation.

**Validates: Requirements 6.2, 6.4**

Oracle note: the spec says "trimmed" without defining the trim set. Python's
``str.strip()`` also strips control chars (\\x1c-\\x1f, \\x85) which are category
Cc. To avoid depending on that ambiguity, generators exclude Cc and Cs
characters; within the remaining space, "whitespace" is Unicode categories
Zs/Zl/Zp (which ``str.strip()`` and the oracle agree on). The oracle uses
``unicodedata`` categories (letters = L*), not ``str.isalpha``/``str.strip``.
"""

import unicodedata

import pytest
from hypothesis import given, settings, strategies as st

from app.domain.models import validate_provider_label

_SPACE_CATS = {"Zs", "Zl", "Zp"}
_ALLOWED_PUNCT = " -'’"


def _is_space(c: str) -> bool:
    return unicodedata.category(c) in _SPACE_CATS


def _oracle_trim(s: str) -> str:
    start, end = 0, len(s)
    while start < end and _is_space(s[start]):
        start += 1
    while end > start and _is_space(s[end - 1]):
        end -= 1
    return s[start:end]


def _oracle_valid(s: str) -> bool:
    t = _oracle_trim(s)
    if not 1 <= len(t) <= 30:
        return False
    letters = [unicodedata.category(c).startswith("L") for c in t]
    if not any(letters):
        return False
    return all(is_l or c in _ALLOWED_PUNCT for c, is_l in zip(t, letters))


_any_char = st.characters(blacklist_categories=("Cc", "Cs"))
_label_char = st.one_of(
    st.characters(whitelist_categories=("Lu", "Ll", "Lo")),
    st.sampled_from(list(" -'’")),
    st.sampled_from(list("123_.@\u00a0\u2003\u2028")),
    _any_char,
)
_free = st.text(alphabet=_label_char, max_size=40)
# Mostly-valid labels with optional surrounding whitespace to hit both outcomes.
_near_valid = st.builds(
    lambda pre, core, post: pre + core + post,
    st.text(alphabet=st.sampled_from([" ", "\u00a0", "\u2003", "\u2028"]), max_size=3),
    st.text(
        alphabet=st.one_of(
            st.characters(whitelist_categories=("Lu", "Ll")),
            st.sampled_from(list(" -'’")),
        ),
        max_size=32,
    ),
    st.text(alphabet=st.sampled_from([" ", "\u00a0", "\u2003", "\u2029"]), max_size=3),
)


@pytest.mark.parametrize("strategy", [_free, _near_valid], ids=["free", "near_valid"])
def test_provider_label_validation_matches_oracle(strategy):
    # Feature: booking-cards-availability, Property 4: Provider label validation
    @settings(max_examples=200, deadline=None)
    @given(strategy)
    def run(s):
        if _oracle_valid(s):
            assert validate_provider_label(s) == _oracle_trim(s)
        else:
            with pytest.raises(ValueError):
                validate_provider_label(s)

    run()
