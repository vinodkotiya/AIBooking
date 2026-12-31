"""Feature: provider-services-pricing, Property 14: Booking outcome by type and price

**Validates: Requirements 11.1, 11.2, 11.3, 11.6**
"""
from decimal import Decimal

from hypothesis import given, settings, strategies as st

from app.domain.schema import booking_outcome

prices = st.decimals(min_value=0, max_value=100000, places=2, allow_nan=False, allow_infinity=False)
positive_prices = prices.filter(lambda p: p > 0)
urls = st.one_of(st.none(), st.text(min_size=1, max_size=50))


# Feature: provider-services-pricing, Property 14: Booking outcome by type and price
@settings(max_examples=100)
@given(price=prices, url=urls)
def test_free_is_confirmed_without_payment(price, url):
    assert booking_outcome("free", price, url) == ("confirmed", None)


# Feature: provider-services-pricing, Property 14: Booking outcome by type and price
@settings(max_examples=100)
@given(price=positive_prices, url=urls)
def test_prepay_positive_price_is_pending_with_url(price, url):
    assert booking_outcome("prepay", price, url) == ("pending", url)


# Feature: provider-services-pricing, Property 14: Booking outcome by type and price
@settings(max_examples=100)
@given(url=urls)
def test_prepay_zero_price_is_confirmed(url):
    assert booking_outcome("prepay", Decimal("0"), url) == ("confirmed", None)
