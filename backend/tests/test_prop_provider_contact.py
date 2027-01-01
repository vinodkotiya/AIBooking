"""Properties 11 and 12: provider contact validation and privacy.

**Validates: Requirements 7.2, 7.3, 7.4, 7.5, 7.6**
"""
from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.db import get_repos
from app.domain.validation import validate_contact_email, validate_contact_phone
from app.ratelimit import default_limiter
from app.routers.public import router
from app.tenancy.provisioning import create_tenant
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service

BASE = "/api/public/tenants/acme"
PROVIDER_KEYS = {"id", "name", "image_url", "description", "availability", "booking_count"}
PHONE_CHARS = set("0123456789 +-().")

# Exclude control (Cc) and surrogate (Cs) characters.
text = st.text(alphabet=st.characters(blacklist_categories=("Cc", "Cs")), max_size=40)
email_like = st.builds(
    lambda a, b, c, pad: pad + a + "@" + b + "." + c + pad,
    st.text(alphabet="abc.+-_ @", max_size=6),
    st.text(alphabet="ab.- @", max_size=6),
    st.text(alphabet="abc. ", max_size=6),
    st.sampled_from(["", " ", "  "]),
)
phone_like = st.builds(
    lambda s, pad: pad + s + pad,
    st.text(alphabet="0123456789 +-().x", max_size=34),
    st.sampled_from(["", " "]),
)
long_email = st.builds(
    lambda n: "a" * n + "@b.co", st.integers(240, 260)
)
any_text = st.one_of(text, email_like, phone_like, long_email)


def _email_oracle(raw: str):
    s = raw.strip()
    if s == "":
        return ("none", None)
    ok = len(s) <= 254 and s.count("@") == 1
    if ok:
        local, domain = s.split("@")
        labels = domain.split(".")
        ok = (
            bool(local)
            and not any(ch.isspace() for ch in local)
            and len(labels) >= 2
            and all(lb and not any(ch.isspace() for ch in lb) for lb in labels)
        )
    return ("ok", s) if ok else ("err", None)


def _phone_oracle(raw: str):
    s = raw.strip()
    if s == "":
        return ("none", None)
    ok = 3 <= len(s) <= 30 and all(ch in PHONE_CHARS for ch in s)
    return ("ok", s) if ok else ("err", None)


def _run(fn, raw):
    try:
        out = fn(raw)
    except ValueError:
        return ("err", None)
    return ("none", None) if out is None else ("ok", out)


@settings(max_examples=200, deadline=None)
@given(raw=any_text)
def test_property_11_email_matches_oracle(raw):
    """Feature: logo-hideprice-paylink, Property 11: Provider contact validation"""
    assert _run(validate_contact_email, raw) == _email_oracle(raw)


@settings(max_examples=200, deadline=None)
@given(raw=any_text)
def test_property_11_phone_matches_oracle(raw):
    """Feature: logo-hideprice-paylink, Property 11: Provider contact validation"""
    assert _run(validate_contact_phone, raw) == _phone_oracle(raw)


def test_property_11_none_passthrough():
    """Feature: logo-hideprice-paylink, Property 11: Provider contact validation"""
    assert validate_contact_email(None) is None
    assert validate_contact_phone(None) is None


class _ResetClient(TestClient):
    def request(self, *args, **kwargs):
        default_limiter.reset()
        return super().request(*args, **kwargs)


def make_client(repos):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    return _ResetClient(app)


token = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=8, max_size=16)
contact_email = st.one_of(st.none(), token.map(lambda t: f"zq{t}@contact.example"))
contact_phone = st.one_of(
    st.none(), st.integers(10**9, 10**10 - 1).map(lambda n: f"+7731{n}")
)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(email=contact_email, phone=contact_phone)
def test_property_12_contact_details_stay_private(email, phone):
    """Feature: logo-hideprice-paylink, Property 12: Provider contact details stay private"""
    repos = make_repos()

    async def seed():
        tid = await create_tenant(
            repos, {"name": "Acme", "tenant_slug": "acme", "timezone": "UTC"}
        )
        pid = await seed_provider(
            repos, tid, name="Pat", description="desc",
            contact_email=email, contact_phone=phone,
        )
        await seed_service(
            repos, tid, provider_id=pid, name="S", description="d", image_url=None,
            session_type="in_person", location="Room", meeting_link=None,
            booking_type="free", active=True,
            duration_prices=[{"duration_minutes": 30, "price": Decimal("0")}],
        )
        return pid

    pid = asyncio.run(seed())
    c = make_client(repos)

    r = c.get(f"{BASE}/providers")
    assert r.status_code == 200
    listed = r.json()
    assert len(listed) == 1
    assert set(listed[0]) == PROVIDER_KEYS

    responses = [r, c.get(BASE), c.get(f"{BASE}/providers/{pid}/services")]
    assert responses[2].status_code == 200
    for resp in responses:
        assert "contact_email" not in resp.text
        assert "contact_phone" not in resp.text
        for value in (email, phone):
            if value is not None:
                assert value not in resp.text
