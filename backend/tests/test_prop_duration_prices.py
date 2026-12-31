"""Feature: provider-services-pricing, Property 8: Service duration-price validation

**Validates: Requirements 5.4, 5.5, 5.6, 5.7**
"""
from decimal import Decimal

from bson import ObjectId
from hypothesis import given, settings, strategies as st
from pydantic import ValidationError

from app.domain.models import ServiceIn

ALLOWED = {15, 30, 45, 60, 90, 120}

durations = st.one_of(st.sampled_from(sorted(ALLOWED)), st.integers(-10, 200))
prices = st.one_of(
    st.integers(-1000, 100000).map(Decimal),
    st.decimals(min_value=Decimal("-100"), max_value=Decimal("10000"), places=2),
)
pairs = st.lists(st.tuples(durations, prices), max_size=8)


def _accepts(pairs_list) -> bool:
    body = {
        "provider_id": str(ObjectId()),
        "name": "Svc",
        "booking_type": "free",
        "session_type": "in_person",
        "location": "Studio",
        "duration_prices": [
            {"duration_minutes": d, "price": str(p)} for d, p in pairs_list
        ],
    }
    try:
        ServiceIn.model_validate(body)
        return True
    except ValidationError:
        return False


def _expected(pairs_list) -> bool:
    ds = [d for d, _ in pairs_list]
    return (
        len(pairs_list) > 0
        and all(d in ALLOWED for d in ds)
        and len(set(ds)) == len(ds)
        and all(p >= 0 for _, p in pairs_list)
    )


# Feature: provider-services-pricing, Property 8: Service duration-price validation
@settings(max_examples=300, deadline=None)
@given(pairs)
def test_duration_price_validation(pairs_list):
    assert _accepts(pairs_list) == _expected(pairs_list)


@settings(max_examples=100, deadline=None)
@given(
    st.lists(st.sampled_from(sorted(ALLOWED)), min_size=1, max_size=6, unique=True),
    st.data(),
)
def test_valid_lists_accepted(ds, data):
    ps = [data.draw(st.integers(0, 100000).map(Decimal)) for _ in ds]
    assert _accepts(list(zip(ds, ps)))
