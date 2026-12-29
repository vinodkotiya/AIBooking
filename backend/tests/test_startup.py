"""Startup behavior: CORS origins, lifespan wiring, and no Mongo dependency (Req 1.6, 5.6)."""
import re
from pathlib import Path

import pytest
from azure.cosmos.exceptions import CosmosHttpResponseError
from fastapi.testclient import TestClient

import app.main as main_mod
from app.config import get_settings
from app.db import get_repos
from tests.conftest import make_repos

BACKEND = Path(__file__).resolve().parent.parent
ORIGINS = ["https://a.example.com", "https://booking.example.org"]


@pytest.fixture
def settings_env(monkeypatch):
    def _apply():
        get_settings.cache_clear()

    monkeypatch.setenv("FRONTEND_ORIGINS", ",".join(ORIGINS))
    _apply()
    yield
    monkeypatch.undo()
    _apply()


def test_cors_allows_only_listed_origins(settings_env):
    client = TestClient(main_mod.create_app())  # lifespan not entered
    for origin in ORIGINS:
        r = client.get("/api/health", headers={"Origin": origin})
        assert r.status_code == 200
        assert r.headers.get("access-control-allow-origin") == origin
    r = client.get("/api/health", headers={"Origin": "https://evil.example.net"})
    assert "access-control-allow-origin" not in r.headers


def _patch_build(monkeypatch, repos, closed):
    async def close():
        closed.append(True)

    monkeypatch.setattr(main_mod, "build_repositories", lambda settings: (repos, close))


def test_lifespan_sets_and_resets_repositories(monkeypatch):
    repos = make_repos()
    closed: list = []
    _patch_build(monkeypatch, repos, closed)
    app = main_mod.create_app()
    with pytest.raises(RuntimeError):
        get_repos()
    with TestClient(app):
        assert get_repos() is repos
    with pytest.raises(RuntimeError):
        get_repos()
    assert closed == [True]


def test_failing_probe_aborts_startup(monkeypatch):
    repos = make_repos()
    closed: list = []
    repos.registry.fail_on(
        "read_item", 1, CosmosHttpResponseError(status_code=500, message="boom")
    )
    _patch_build(monkeypatch, repos, closed)
    app = main_mod.create_app()
    with pytest.raises(CosmosHttpResponseError):
        with TestClient(app):
            pass
    with pytest.raises(RuntimeError):
        get_repos()
    assert closed == [True]


_IMPORT_RE = re.compile(
    r"^\s*(?:import|from)\s+(?:motor|mongomock)(?:[.\s]|$)", re.MULTILINE
)


def test_no_motor_or_mongomock_imports():
    offenders = []
    for sub in ("app", "scripts", "tests"):
        for path in (BACKEND / sub).rglob("*.py"):
            if ".venv" in path.parts or path.resolve() == Path(__file__).resolve():
                continue
            if _IMPORT_RE.search(path.read_text(encoding="utf-8")):
                offenders.append(str(path))
    assert not offenders


def test_requirements_have_no_mongo_drivers():
    lines = (BACKEND / "requirements.txt").read_text(encoding="utf-8").splitlines()
    bad = [l for l in lines if re.search(r"motor|mongomock", l, re.IGNORECASE)]
    assert not bad
