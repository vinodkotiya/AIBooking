"""Smoke tests. Requirements 1.4, 15.1, 15.4, 16.3."""
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import CONTAINER_NAMES
from app.main import create_app
from app.repo.specs import CONTAINER_SPECS


def test_seven_containers_with_expected_names():
    expected = {"tenants", "users", "services", "bookings", "availability", "slot_claims", "registry"}
    assert set(CONTAINER_NAMES) == expected
    assert set(CONTAINER_SPECS) == expected


def test_unique_tenant_slug_key_declared():
    assert ("/tenant_slug",) in CONTAINER_SPECS["tenants"].unique_keys


def _has_upload(app):
    for path, item in app.openapi().get("paths", {}).items():
        for op in item.values():
            content = (op.get("requestBody") or {}).get("content", {})
            if "multipart/form-data" in content or "upload" in path.lower():
                return True
    for r in app.routes:
        if "upload" in getattr(r, "path", "").lower():
            return True
        for p in getattr(getattr(r, "dependant", None), "body_params", []) or []:
            if "File" in type(p.field_info).__name__:
                return True
    return False


def test_no_file_upload_route_registered():
    assert not _has_upload(create_app())


def test_cors_header_only_for_configured_origin(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGINS", "https://app.example.com")
    get_settings.cache_clear()
    try:
        client = TestClient(create_app())  # no lifespan
        good = client.get("/api/health", headers={"Origin": "https://app.example.com"})
        bad = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
        assert good.headers.get("access-control-allow-origin") == "https://app.example.com"
        assert "access-control-allow-origin" not in bad.headers
    finally:
        get_settings.cache_clear()
