"""Unit tests for self-service sign-in: full-app wiring, admin 403, settings, .env.example.

Complements test_me_onboarding_routes.py (which covers /api/me and /api/onboarding in isolation).
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth.jwt_validator import JwtError, build_validator, get_validator
from app.config import Settings
from app.db import get_repos
from app.main import create_app
from app.ratelimit import get_onboarding_limiter
from tests.conftest import make_repos

CIAM_CLAIMS = {"oid": "ciam-oid-1", "emails": ["ciam.user@example.com"], "name": "Cia Mu"}


class StubValidator:
    async def validate(self, token: str) -> dict:
        if token != "good":
            raise JwtError("bad")
        return dict(CIAM_CLAIMS)


@pytest.fixture(autouse=True)
def _reset_limiter():
    get_onboarding_limiter().reset()
    yield
    get_onboarding_limiter().reset()


@pytest.fixture
def full_client():
    repos = make_repos()
    app = create_app()  # TestClient not used as a context manager: lifespan does not run
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_validator] = lambda: StubValidator()
    return TestClient(app)


AUTH = {"Authorization": "Bearer good"}


def test_routes_auto_discovered():
    paths = set(create_app().openapi()["paths"])
    assert "/api/me" in paths and "/api/onboarding" in paths


@pytest.mark.parametrize("path", ["/api/admin/tenant", "/api/admin/services"])
def test_admin_endpoint_unprovisioned_identity_is_403(full_client, path):
    r = full_client.get(path, headers=AUTH)
    assert r.status_code == 403


def test_admin_endpoint_bad_token_is_401(full_client):
    assert full_client.get("/api/admin/tenant", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_end_to_end_with_emails_claim(full_client):
    me = full_client.get("/api/me", headers=AUTH)
    assert me.status_code == 200
    assert me.json() == {"email": "ciam.user@example.com", "name": "Cia Mu", "user": None, "tenant": None}

    created = full_client.post("/api/onboarding", headers=AUTH)
    assert created.status_code == 201
    body = created.json()
    assert body["user"]["role"] == "admin"

    assert full_client.get("/api/me", headers=AUTH).json() == body
    # Once provisioned, the admin endpoint is reachable.
    assert full_client.get("/api/admin/tenant", headers=AUTH).status_code == 200


def test_me_and_onboarding_require_token(full_client):
    assert full_client.get("/api/me").status_code == 401
    assert full_client.post("/api/onboarding").status_code == 401


def test_settings_defaults(monkeypatch):
    for k in ("ONBOARDING_RATE_LIMIT", "ONBOARDING_RATE_WINDOW_SECONDS", "AUTH_ISSUERS",
              "AUTH_JWKS_URL", "AUTH_AUDIENCES"):
        monkeypatch.delenv(k, raising=False)
    s = Settings()
    assert s.onboarding_rate_limit == 5
    assert s.onboarding_rate_window_seconds == 60
    assert s.auth_issuers == s.auth_jwks_url == s.auth_audiences == ""
    assert s.issuer_list == [] and s.audience_list == []


def test_settings_lists_are_split_and_trimmed():
    s = Settings(auth_issuers=" a , b ,,", auth_audiences="x,api://x")
    assert s.issuer_list == ["a", "b"]
    assert s.audience_list == ["x", "api://x"]


def test_build_validator_empty_auth_uses_workforce_defaults():
    v = build_validator(Settings(entra_tenant_id="tid", entra_client_id="cid",
                                 auth_issuers="", auth_jwks_url="", auth_audiences=""))
    assert v._jwks_uri == "https://login.microsoftonline.com/tid/discovery/v2.0/keys"
    assert v._audiences == ["cid", "api://cid"]
    assert v._issuers == ["https://login.microsoftonline.com/tid/v2.0", "https://sts.windows.net/tid/"]


def test_build_validator_uses_overrides():
    v = build_validator(Settings(
        entra_tenant_id="tid", entra_client_id="cid",
        auth_issuers="https://iss/v2.0", auth_jwks_url="https://jwks/keys", auth_audiences="aud1,aud2",
    ))
    assert v._jwks_uri == "https://jwks/keys"
    assert v._issuers == ["https://iss/v2.0"]
    assert v._audiences == ["aud1", "aud2"]


def test_env_example_lists_new_settings():
    text = (Path(__file__).resolve().parents[1] / ".env.example").read_text(encoding="utf-8")
    keys = {ln.split("=", 1)[0].strip() for ln in text.splitlines() if "=" in ln and not ln.lstrip().startswith("#")}
    for name in ("AUTH_ISSUERS", "AUTH_JWKS_URL", "AUTH_AUDIENCES",
                 "ONBOARDING_RATE_LIMIT", "ONBOARDING_RATE_WINDOW_SECONDS"):
        assert name in keys
