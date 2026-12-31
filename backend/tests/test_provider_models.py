"""Unit tests for currency, schema helpers and the provider/service models (spec provider-services-pricing, 1.1)."""
from datetime import time
from decimal import Decimal

import pytest
from bson import ObjectId
from pydantic import ValidationError

from app.domain.currency import ISO_4217, validate_currency
from app.domain.models import (
    AvailabilityEntryIn,
    BookingIn,
    Provider,
    ProviderIn,
    Service,
    ServiceIn,
    TenantUpdateIn,
)
from app.domain.schema import SCHEMA_VERSION, booking_outcome, is_current, visible_providers

PID = str(ObjectId())


def svc(**over):
    base = dict(
        provider_id=PID, name="Cut", booking_type="free", session_type="in_person",
        location="Room 1", duration_prices=[{"duration_minutes": 30, "price": "10"}],
    )
    base.update(over)
    return base


def test_currency():
    assert validate_currency("CAD") == "CAD" and "USD" in ISO_4217
    for bad in ["cad", "CA", "CADD", "XXX", "", "C4D", "ÅÅÅ"]:
        with pytest.raises(ValueError):
            validate_currency(bad)


def test_tenant_update_currency():
    assert TenantUpdateIn(currency="EUR").currency == "EUR"
    with pytest.raises(ValidationError):
        TenantUpdateIn(currency="eur")


def test_provider_in():
    p = ProviderIn(name=" Pat ")
    assert p.name == "Pat" and p.buffer_minutes == 0
    with pytest.raises(ValidationError):
        ProviderIn(name="  ")
    with pytest.raises(ValidationError):
        ProviderIn(name="x", buffer_minutes=-1)


def test_provider_weekly_windows():
    w = lambda d, a, b: {"weekday": d, "start": a, "end": b}
    ProviderIn(name="x", weekly_hours=[w(0, "09:00", "12:00"), w(0, "12:00", "15:00"), w(1, "09:00", "12:00")])
    with pytest.raises(ValidationError):
        ProviderIn(name="x", weekly_hours=[w(0, "09:00", "12:00"), w(0, "11:00", "15:00")])
    with pytest.raises(ValidationError):
        ProviderIn(name="x", weekly_hours=[w(0, "12:00", "09:00")])


def test_service_duration_prices():
    s = ServiceIn(**svc(duration_prices=[{"duration_minutes": 90, "price": "0"}, {"duration_minutes": 120, "price": "5.5"}]))
    assert s.duration_prices[1].price == Decimal("5.5")
    for bad in (
        [],
        [{"duration_minutes": 20, "price": "1"}],
        [{"duration_minutes": 30, "price": "1"}, {"duration_minutes": 30, "price": "2"}],
        [{"duration_minutes": 30, "price": "-1"}],
        [{"duration_minutes": 30, "price": "abc"}],
    ):
        with pytest.raises(ValidationError):
            ServiceIn(**svc(duration_prices=bad))


def test_service_conditionals():
    zero = [{"duration_minutes": 30, "price": "0"}]
    # price 0 with prepay is allowed
    ServiceIn(**svc(booking_type="prepay", payment_url="https://pay.example/x", duration_prices=zero))
    for over in (
        dict(booking_type="prepay"),
        dict(booking_type="prepay", payment_url="http://pay.example"),
        dict(session_type="online"),
        dict(session_type="in_person", location=" "),
    ):
        with pytest.raises(ValidationError):
            ServiceIn(**svc(**over))
    ServiceIn(**svc(session_type="online", meeting_link="https://meet.example/a", location=None))


def test_documents_default_schema_version():
    tid = ObjectId()
    prov = Provider(tenant_id=tid, name="Pat")
    assert prov.schema_version == SCHEMA_VERSION == 2 and prov.active
    doc = Service(tenant_id=tid, **svc()).to_document()
    assert doc["schema_version"] == 2 and doc["kind"] == "service"
    assert Service.from_document(doc).duration_prices[0].duration_minutes == 30


def test_availability_and_booking_in():
    a = dict(date="2025-01-06", start_time="09:00", end_time="10:00", type="blocked")
    assert AvailabilityEntryIn(provider_id=PID, **a).start_time == time(9)
    with pytest.raises(ValidationError):
        AvailabilityEntryIn(**a)
    with pytest.raises(ValidationError):
        AvailabilityEntryIn(provider_id=PID, **{**a, "end_time": "09:00"})
    b = BookingIn(
        provider_id=PID, service_id=PID, start_datetime="2025-01-06T09:00:00+00:00", duration=90,
        customer_name="A", customer_email="a@b.co", customer_phone="1", price="0", currency="USD",
    )
    assert not hasattr(b, "price") and not hasattr(b, "currency")
    with pytest.raises(ValidationError):
        BookingIn(service_id=PID, start_datetime="2025-01-06T09:00:00+00:00", duration=30,
                  customer_name="A", customer_email="a@b.co", customer_phone="1")


def test_schema_helpers():
    assert is_current({"schema_version": 2}) and not is_current({}) and not is_current({"schema_version": 1})
    assert booking_outcome("free", Decimal("10"), "u") == ("confirmed", None)
    assert booking_outcome("prepay", Decimal("10"), "u") == ("pending", "u")
    assert booking_outcome("prepay", Decimal("0"), "u") == ("confirmed", None)


def test_visible_providers():
    a, b, c = ObjectId(), ObjectId(), ObjectId()
    providers = [{"_id": a, "active": True}, {"_id": b, "active": False}, {"_id": c, "active": True}]
    services = [
        {"provider_id": a, "active": True}, {"provider_id": b, "active": True},
        {"provider_id": c, "active": False}, {"provider_id": a, "active": False},
    ]
    assert [p["_id"] for p in visible_providers(providers, services)] == [a]
