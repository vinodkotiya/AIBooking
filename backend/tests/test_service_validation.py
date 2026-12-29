"""Property test for service validation on POST /api/admin/services.

Feature: multi-tenant-booking-mvp, Property 16: Service validation
**Validates: Requirements 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9**
"""
from __future__ import annotations

import asyncio
from decimal import Decimal
from urllib.parse import urlparse

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_services import router
from app.tenancy.repository import Cond
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service

TENANT_A = ObjectId()
TENANT_B = ObjectId()
OWN_PROVIDER = ObjectId()
OTHER_PROVIDER = ObjectId()
MISSING_PROVIDER = ObjectId()
# A service document (not a provider) in tenant A: must not count as a provider.
SERVICE_DOC_ID = ObjectId()

ALLOWED = {15, 30, 45, 60}

durations_st = st.lists(st.sampled_from([0, 10, 15, 30, 45, 60, 90, -15]), min_size=0, max_size=4)
price_st = st.sampled_from(["0", "0.00", "12.50", "100", "-1", "-0.01"])
buffer_st = st.sampled_from([0, 5, 30, -1, -15])
url_st = st.sampled_from(
    [None, "", "https://pay.example.com/x", "http://pay.example.com/x", "ftp://pay.example.com", "https://", "pay.example.com"]
)
text_st = st.sampled_from([None, "", "   ", "https://meet.example.com/a", "Room 5, Main St"])
provider_st = st.sampled_from(["none", "own", "other_tenant", "missing", "service_doc"])


@st.composite
def payloads(draw):
    return {
        "durations": draw(durations_st),
        "price": draw(price_st),
        "buffer_minutes": draw(buffer_st),
        "booking_type": draw(st.sampled_from(["free", "prepay"])),
        "session_type": draw(st.sampled_from(["in_person", "online"])),
        "payment_url": draw(url_st),
        "meeting_link": draw(text_st),
        "location": draw(text_st),
        "provider": draw(provider_st),
    }


def _https(url):
    if not url:
        return False
    p = urlparse(url)
    return p.scheme == "https" and bool(p.netloc)


def _expected_valid(p) -> bool:
    if not p["durations"] or any(d not in ALLOWED for d in p["durations"]):
        return False
    price = Decimal(p["price"])
    if price < 0 or p["buffer_minutes"] < 0:
        return False
    if price == 0 and p["booking_type"] != "free":
        return False
    if p["booking_type"] == "prepay" and not _https(p["payment_url"]):
        return False
    if p["session_type"] == "online" and not (p["meeting_link"] and p["meeting_link"].strip()):
        return False
    if p["session_type"] == "in_person" and not (p["location"] and p["location"].strip()):
        return False
    if p["provider"] not in ("none", "own"):
        return False
    return True


def _body(p) -> dict:
    body = {
        "name": "Consultation",
        "description": "desc",
        "durations": p["durations"],
        "price": p["price"],
        "buffer_minutes": p["buffer_minutes"],
        "booking_type": p["booking_type"],
        "session_type": p["session_type"],
        "payment_url": p["payment_url"],
        "meeting_link": p["meeting_link"],
        "location": p["location"],
        # A tenant_id in the body must be ignored, never cause a failure.
        "tenant_id": str(TENANT_B),
    }
    pid = {
        "none": None,
        "own": OWN_PROVIDER,
        "other_tenant": OTHER_PROVIDER,
        "missing": MISSING_PROVIDER,
        "service_doc": SERVICE_DOC_ID,
    }[p["provider"]]
    body["provider_id"] = str(pid) if pid else None
    return body


def _make_client():
    repos = make_repos()

    async def seed():
        await seed_provider(repos, TENANT_A, _id=OWN_PROVIDER, name="P-A")
        await seed_provider(repos, TENANT_B, _id=OTHER_PROVIDER, name="P-B")
        await seed_service(repos, TENANT_A, _id=SERVICE_DOC_ID, name="S")

    asyncio.run(seed())

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT_A, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app), repos

@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(payloads())
def test_property_16_service_validation(p):
    client, repos = _make_client()
    resp = client.post("/api/admin/services", json=_body(p))
    expected = _expected_valid(p)

    if expected:
        assert resp.status_code == 201, (p, resp.text)
        data = resp.json()
        assert data["tenant_id"] == str(TENANT_A)
        assert data["durations"] == p["durations"]
        assert data["active"] is True
    else:
        assert resp.status_code == 422, (p, resp.status_code, resp.text)

    named = asyncio.run(
        repos.scoped("services", TENANT_A, "service").list([Cond("name", "=", "Consultation")])
    )
    stored = len(named)
    assert stored == (1 if expected else 0)
