import pytest
from hypothesis import given, strategies as st
from pydantic import ValidationError

from app.domain.models import DurationPriceIn, Tenant, TenantUpdateIn
from app.domain.validation import validate_logo_url, validate_service_conditionals


def _cond(booking_type, payment_url):
    validate_service_conditionals(
        booking_type=booking_type,
        session_type="online",
        payment_url=payment_url,
        meeting_link="https://m.example/x",
        location=None,
    )


def test_logo_empty_is_none():
    assert validate_logo_url("   ") is None
    assert validate_logo_url(None) is None


def test_logo_trims_and_accepts_https():
    assert validate_logo_url("  https://a.example/l.png ") == "https://a.example/l.png"


@pytest.mark.parametrize("v", ["http://a.example/l.png", "https://", "ftp://a.example/x", "nonsense"])
def test_logo_rejects_bad(v):
    with pytest.raises(ValueError):
        validate_logo_url(v)


def test_logo_rejects_too_long():
    with pytest.raises(ValueError):
        validate_logo_url("https://a.example/" + "x" * 500)


@given(st.text(max_size=40))
def test_logo_property(s):
    # Feature: logo-hideprice-paylink, Property 1
    t = s.strip()
    if not t:
        assert validate_logo_url(s) is None
    else:
        try:
            out = validate_logo_url(s)
        except ValueError:
            return
        assert out == t and out.startswith("https://") and len(out) <= 500


def test_payment_url_rules():
    _cond("free", None)
    _cond("free", "")
    _cond("free", "https://pay.example/x")
    _cond("prepay", "https://pay.example/x")
    with pytest.raises(ValueError):
        _cond("free", "http://pay.example/x")
    with pytest.raises(ValueError):
        _cond("prepay", None)
    with pytest.raises(ValueError):
        _cond("prepay", "http://pay.example/x")


def test_tenant_logo_optional_and_validated():
    kw = dict(name="A", tenant_slug="a", timezone="UTC")
    assert Tenant(**kw).logo_url is None
    assert Tenant(**kw, logo_url="https://a.example/l.png").logo_url == "https://a.example/l.png"
    with pytest.raises(ValidationError):
        Tenant(**kw, logo_url="http://a.example/l.png")


def test_tenant_update_logo_only_and_clear():
    u = TenantUpdateIn(logo_url="")
    assert u.logo_url is None and "logo_url" in u.model_fields_set
    assert TenantUpdateIn(logo_url="https://a.example/l.png").logo_url
    with pytest.raises(ValidationError):
        TenantUpdateIn()
    with pytest.raises(ValidationError):
        TenantUpdateIn(logo_url="http://x.example/l.png")


def test_hide_price_defaults_false():
    assert DurationPriceIn(duration_minutes=30, price=5).hide_price is False
    assert DurationPriceIn(duration_minutes=30, price=5, hide_price=True).hide_price is True
