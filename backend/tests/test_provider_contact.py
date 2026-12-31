"""Provider contact email/phone: validation, admin round trip, absence from public output."""
from __future__ import annotations

import pytest
from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.domain.validation import validate_contact_email, validate_contact_phone
from app.routers.admin_providers import router
from tests.conftest import make_repos


def _client(repos):
    app = FastAPI()
    app.include_router(router)
    tenant = ObjectId()
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tenant, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return TestClient(app)


def test_email_rules():
    assert validate_contact_email("  a@b.co ") == "a@b.co"
    assert validate_contact_email("   ") is None
    assert validate_contact_email(None) is None
    for bad in ("nope", "a@b", "a b@c.de", "@b.co", "a@@b.co"):
        with pytest.raises(ValueError):
            validate_contact_email(bad)
    long_ok = "a" * 242 + "@b.co"  # 247
    assert validate_contact_email(long_ok) == long_ok
    with pytest.raises(ValueError):
        validate_contact_email("a" * 250 + "@b.co")


def test_phone_rules():
    assert validate_contact_phone(" +1 (555) 123-4567 ") == "+1 (555) 123-4567"
    assert validate_contact_phone("123") == "123"
    assert validate_contact_phone("") is None
    for bad in ("12", "1" * 31, "555-CALL", "12#34"):
        with pytest.raises(ValueError):
            validate_contact_phone(bad)


def test_admin_roundtrip_and_clear():
    c = _client(make_repos())
    r = c.post("/api/admin/providers", json={"name": "Ann", "contact_email": " ann@x.io ", "contact_phone": "+44 20.1"})
    assert r.status_code == 201, r.text
    assert r.json()["contact_email"] == "ann@x.io" and r.json()["contact_phone"] == "+44 20.1"
    pid = r.json()["id"]
    assert c.get(f"/api/admin/providers/{pid}").json()["contact_email"] == "ann@x.io"
    assert c.get("/api/admin/providers").json()[0]["contact_phone"] == "+44 20.1"

    r = c.put(f"/api/admin/providers/{pid}", json={"name": "Ann", "contact_email": " ", "contact_phone": ""})
    assert r.status_code == 200
    assert r.json()["contact_email"] is None and r.json()["contact_phone"] is None


def test_admin_invalid_contact_422_and_unchanged():
    c = _client(make_repos())
    pid = c.post("/api/admin/providers", json={"name": "Ann", "contact_email": "a@b.co"}).json()["id"]
    assert c.put(f"/api/admin/providers/{pid}", json={"name": "Z", "contact_email": "bad"}).status_code == 422
    assert c.put(f"/api/admin/providers/{pid}", json={"name": "Z", "contact_phone": "ab"}).status_code == 422
    got = c.get(f"/api/admin/providers/{pid}").json()
    assert got["name"] == "Ann" and got["contact_email"] == "a@b.co"


def test_missing_contact_defaults_to_null():
    c = _client(make_repos())
    r = c.post("/api/admin/providers", json={"name": "Ann"})
    assert r.json()["contact_email"] is None and r.json()["contact_phone"] is None
