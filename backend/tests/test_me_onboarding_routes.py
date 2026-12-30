import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_identity
from app.auth.identity import Identity
from app.auth.jwt_validator import get_validator
from app.db import get_repos
from app.ratelimit import get_onboarding_limiter
from app.routers import me, onboarding
import app.tenancy.onboarding as onboarding_service
from tests.conftest import make_repos


def _client(identity: Identity | None = Identity(oid="oid-1", email="a@b.com", name="Ann Lee")):
    repos = make_repos()
    app = FastAPI()
    app.include_router(me.router)
    app.include_router(onboarding.router)
    app.dependency_overrides[get_repos] = lambda: repos
    if identity is not None:
        app.dependency_overrides[get_current_identity] = lambda: identity
    else:
        app.dependency_overrides[get_validator] = lambda: object()  # never reached without a token
    return TestClient(app), app


@pytest.fixture(autouse=True)
def _reset_limiter():
    get_onboarding_limiter().reset()
    yield
    get_onboarding_limiter().reset()


def test_me_unauthenticated_is_401():
    c, _ = _client(identity=None)
    assert c.get("/api/me").status_code == 401


def test_me_unprovisioned():
    c, _ = _client()
    r = c.get("/api/me")
    assert r.status_code == 200
    assert r.json() == {"email": "a@b.com", "name": "Ann Lee", "user": None, "tenant": None}


def test_onboarding_creates_then_is_idempotent_and_me_matches():
    c, _ = _client()
    r1 = c.post("/api/onboarding", json={"timezone": "Europe/Paris"})
    assert r1.status_code == 201
    b1 = r1.json()
    assert b1["user"]["role"] == "admin" and b1["user"]["name"] == "Ann Lee"
    assert b1["tenant"]["tenant_slug"] == "ann-lee"
    assert b1["tenant"]["timezone"] == "Europe/Paris"
    assert isinstance(b1["tenant"]["id"], str) and isinstance(b1["user"]["id"], str)

    r2 = c.post("/api/onboarding")  # empty body allowed
    assert r2.status_code == 200
    assert r2.json()["tenant"]["id"] == b1["tenant"]["id"]

    assert c.get("/api/me").json() == b1


def test_onboarding_invalid_timezone_falls_back_to_utc():
    c, _ = _client()
    r = c.post("/api/onboarding", json={"timezone": "Not/AZone"})
    assert r.status_code == 201
    assert r.json()["tenant"]["timezone"] == "UTC"


def test_onboarding_email_owned_by_other_oid_is_409():
    c, app = _client()
    assert c.post("/api/onboarding").status_code == 201
    other = Identity(oid="oid-2", email="a@b.com", name=None)
    app.dependency_overrides[get_current_identity] = lambda: other
    r = c.post("/api/onboarding")
    assert r.status_code == 409
    assert r.json()["detail"] == "An account with this email already exists"


def test_onboarding_failure_is_500_without_details(monkeypatch):
    async def boom(*a, **k):
        raise onboarding_service.OnboardingFailed("secret internal text")

    monkeypatch.setattr(onboarding, "onboard", boom)
    c, _ = _client()
    r = c.post("/api/onboarding")
    assert r.status_code == 500
    assert r.json() == {"detail": "Onboarding failed"}


def test_onboarding_rate_limited_per_oid():
    c, app = _client()
    limit = get_onboarding_limiter().limit
    for _ in range(limit):
        assert c.post("/api/onboarding").status_code in (200, 201)
    r = c.post("/api/onboarding")
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1
    app.dependency_overrides[get_current_identity] = lambda: Identity(oid="oid-9", email="z@y.com", name=None)
    assert c.post("/api/onboarding").status_code == 201
