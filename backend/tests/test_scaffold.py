import pytest
from azure.cosmos.exceptions import CosmosResourceExistsError
from bson import ObjectId
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import CONTAINER_NAMES
from app.main import create_app
from app.repo.specs import CONTAINER_SPECS
from app.tenancy.provisioning import SlugTaken, create_tenant
from tests.conftest import make_repos
from tests.fakes.fake_container import make_fake_container

SPEC_NAMES = {"tenants", "users", "services", "bookings", "availability", "slot_claims", "registry"}


def test_container_names_match_specs():
    assert len(CONTAINER_NAMES) == 7
    assert set(CONTAINER_NAMES) == SPEC_NAMES
    assert set(CONTAINER_SPECS) == set(CONTAINER_NAMES)


def test_unique_keys_declared():
    assert CONTAINER_SPECS["tenants"].unique_keys == (("/tenant_slug",),)
    assert set(CONTAINER_SPECS["users"].unique_keys) == {("/oid",), ("/email",)}
    assert all(s.partition_key_path == "/tenant_id" for s in CONTAINER_SPECS.values())


async def test_fake_container_enforces_tenant_slug_unique_key():
    tenants = make_fake_container("tenants")
    await tenants.create_item({"id": "1", "tenant_id": "t", "tenant_slug": "acme"})
    with pytest.raises(CosmosResourceExistsError):
        await tenants.create_item({"id": "2", "tenant_id": "t", "tenant_slug": "acme"})


async def test_registry_slug_uniqueness_across_tenants():
    repos = make_repos()
    await create_tenant(repos, {"_id": ObjectId(), "name": "A", "tenant_slug": "acme", "timezone": "UTC"})
    with pytest.raises(SlugTaken):
        await create_tenant(repos, {"_id": ObjectId(), "name": "B", "tenant_slug": "acme", "timezone": "UTC"})


def _cors_client(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGINS", "https://app.example.com")
    get_settings.cache_clear()
    return TestClient(create_app())  # no `with`: lifespan (Cosmos) does not run


def test_cors_only_configured_origin(monkeypatch):
    try:
        client = _cors_client(monkeypatch)
        ok = client.get("/api/health", headers={"Origin": "https://app.example.com"})
        bad = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
        assert ok.status_code == 200
        assert ok.headers.get("access-control-allow-origin") == "https://app.example.com"
        assert "access-control-allow-origin" not in bad.headers
    finally:
        get_settings.cache_clear()
