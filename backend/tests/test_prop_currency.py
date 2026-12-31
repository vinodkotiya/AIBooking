"""Property test for currency validation.

Feature: provider-services-pricing, Property 1: Currency validation
Validates: Requirements 1.1, 1.4

Model-level only: the admin tenant route does not yet accept currency, so the
"stored currency unchanged on rejection" part is checked as: a rejected
TenantUpdateIn never yields a model (so nothing can be applied to storage).
"""
from __future__ import annotations

import pytest
from hypothesis import given, settings, strategies as st
from pydantic import ValidationError

from app.domain.currency import ISO_4217, validate_currency
from app.domain.models import TenantUpdateIn

_codes = st.sampled_from(sorted(ISO_4217))
_near_miss = st.one_of(
    _codes.map(str.lower),
    _codes.map(lambda c: c + "X"),
    _codes.map(lambda c: c[:2]),
    _codes.map(lambda c: " " + c),
    st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ", min_size=3, max_size=3),
)
_any = st.one_of(st.text(max_size=6), _near_miss, _codes)


def _expected(s: str) -> bool:
    return len(s) == 3 and s.isascii() and s.isalpha() and s.isupper() and s in ISO_4217


@settings(max_examples=200)
@given(s=_any)
def test_currency_validation_iff_iso_4217(s: str) -> None:
    # Feature: provider-services-pricing, Property 1: Currency validation
    if _expected(s):
        assert validate_currency(s) == s
        assert TenantUpdateIn(currency=s).currency == s
    else:
        with pytest.raises(ValueError):
            validate_currency(s)
        with pytest.raises(ValidationError):
            TenantUpdateIn(currency=s)


@settings(max_examples=100)
@given(stored=_codes, s=_near_miss.filter(lambda x: not _expected(x)))
def test_rejected_update_leaves_stored_currency_unchanged(stored: str, s: str) -> None:
    # Feature: provider-services-pricing, Property 1: Currency validation
    tenant = {"currency": stored}
    try:
        update = TenantUpdateIn(currency=s)
    except ValidationError:
        update = None
    if update is not None:
        tenant["currency"] = update.currency
    assert tenant["currency"] == stored
