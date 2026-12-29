import pytest

from app.config import Settings

ENV_VARS = [
    "COSMOS_ENDPOINT",
    "COSMOS_KEY",
    "COSMOS_DATABASE",
    "FRONTEND_ORIGINS",
    "FRONTEND_ORIGIN",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def test_defaults():
    s = Settings()
    assert s.cosmos_key == ""
    assert s.cosmos_database == "booking"


def test_env_override(monkeypatch):
    monkeypatch.setenv("COSMOS_ENDPOINT", "https://x.documents.azure.com:443/")
    monkeypatch.setenv("COSMOS_KEY", "secret")
    monkeypatch.setenv("COSMOS_DATABASE", "other")
    s = Settings()
    assert s.cosmos_endpoint == "https://x.documents.azure.com:443/"
    assert s.cosmos_key == "secret"
    assert s.cosmos_database == "other"


def test_frontend_origins_split_trim_drop_empty(monkeypatch):
    monkeypatch.setenv(
        "FRONTEND_ORIGINS", " https://a.com , ,https://b.com,, https://c.com "
    )
    assert Settings().frontend_origin_list == [
        "https://a.com",
        "https://b.com",
        "https://c.com",
    ]


def test_fallback_to_legacy_origin_when_origins_unset(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://legacy.com")
    assert Settings().frontend_origin_list == ["https://legacy.com"]


@pytest.mark.parametrize("value", ["", "  ", " , ,"])
def test_fallback_when_origins_empty(monkeypatch, value):
    monkeypatch.setenv("FRONTEND_ORIGINS", value)
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://legacy.com")
    assert Settings().frontend_origin_list == ["https://legacy.com"]


def test_origins_take_precedence_over_legacy(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGINS", "https://new.com")
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://legacy.com")
    assert Settings().frontend_origin_list == ["https://new.com"]


def test_default_origin_when_nothing_set():
    assert Settings().frontend_origin_list == ["http://localhost:5173"]
