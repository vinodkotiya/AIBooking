"""Smoke tests: Bicep templates match CONTAINER_SPECS and contain no secrets (Req 5.1, 5.5)."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.repo.specs import CONTAINER_SPECS

INFRA = Path(__file__).resolve().parents[2] / "infra"
COSMOS_BICEP = INFRA / "modules" / "cosmos.bicep"


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def _bicep_files() -> list[Path]:
    return sorted(INFRA.rglob("*.bicep")) + sorted(INFRA.rglob("*.bicepparam"))


def _parse_containers() -> dict[str, list[list[str]]]:
    text = _strip_comments(COSMOS_BICEP.read_text(encoding="utf-8"))
    m = re.search(r"var\s+containers\s*=\s*\[(.*?)\n\]", text, flags=re.S)
    assert m, "containers variable not found in cosmos.bicep"
    body = m.group(1)
    parts = re.split(r"(?m)^\s*name:\s*'([^']+)'", body)
    result: dict[str, list[list[str]]] = {}
    for name, rest in zip(parts[1::2], parts[2::2]):
        keys = [
            re.findall(r"'([^']+)'", paths)
            for paths in re.findall(r"paths:\s*\[([^\]]*)\]", rest)
        ]
        result[name] = keys
    return result


def test_every_container_spec_is_declared_with_unique_keys():
    declared = _parse_containers()
    assert set(declared) == set(CONTAINER_SPECS)
    for name, spec in CONTAINER_SPECS.items():
        assert declared[name] == [list(k) for k in spec.unique_keys], name


def test_partition_key_is_tenant_id_on_all_containers():
    text = _strip_comments(COSMOS_BICEP.read_text(encoding="utf-8"))
    assert re.search(r"var\s+partitionKeyPath\s*=\s*'/tenant_id'", text)
    # The container resource must use that variable as its only partition key path.
    assert re.search(r"partitionKey:\s*\{\s*paths:\s*\[\s*partitionKeyPath\s*\]", text)
    assert all(s.partition_key_path == "/tenant_id" for s in CONTAINER_SPECS.values())


def test_no_secret_literals_in_infra():
    files = _bicep_files()
    assert files
    for f in files:
        text = _strip_comments(f.read_text(encoding="utf-8"))
        assert "AccountKey=" not in text, f
        assert not re.search(r"password", text, flags=re.I), f
        assert not re.search(r"COSMOS_KEY", text), f
        assert not re.search(r"['\"][A-Za-z0-9+/]{40,}={0,2}['\"]", text), f
        assert not re.search(r"['\"][0-9a-fA-F]{32,}['\"]", text), f


def test_no_cosmos_key_app_setting():
    for f in _bicep_files():
        text = _strip_comments(f.read_text(encoding="utf-8"))
        assert not re.search(r"name:\s*'COSMOS_KEY'", text), f


@pytest.mark.skipif(shutil.which("az") is None, reason="az CLI not available")
def test_az_bicep_build_succeeds():
    proc = subprocess.run(
        [shutil.which("az"), "bicep", "build", "--file", str(INFRA / "main.bicep"), "--stdout"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert proc.returncode == 0, proc.stderr


def test_appservice_maps_auth_params_to_app_settings():
    text = _strip_comments((INFRA / "modules" / "appservice.bicep").read_text(encoding="utf-8"))
    for setting, param in [
        ("AUTH_ISSUERS", "authIssuers"),
        ("AUTH_JWKS_URL", "authJwksUrl"),
        ("AUTH_AUDIENCES", "authAudiences"),
    ]:
        assert re.search(rf"name:\s*'{setting}',\s*value:\s*{param}\b", text), setting


def test_appservice_maps_email_app_settings():
    text = _strip_comments((INFRA / "modules" / "appservice.bicep").read_text(encoding="utf-8"))
    assert re.search(r"name:\s*'ACS_EMAIL_ENDPOINT'", text)
    assert re.search(r"name:\s*'EMAIL_SENDER'", text)


def test_no_acs_connection_string_in_infra():
    files = sorted(INFRA.rglob("*.bicep")) + [INFRA / "main.json"]
    for f in files:
        assert f.exists(), f
        assert "ACS_EMAIL_CONNECTION_STRING" not in f.read_text(encoding="utf-8"), f


def test_requirements_lists_azure_communication_email():
    req = Path(__file__).resolve().parents[1] / "requirements.txt"
    names = [
        re.split(r"[<>=!~\[; ]", ln.strip(), maxsplit=1)[0].lower()
        for ln in req.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    assert "azure-communication-email" in names


def test_public_base_url_wired_through_infra_and_docs():
    root = Path(__file__).resolve().parents[2]
    bicep = _strip_comments((INFRA / "modules" / "appservice.bicep").read_text(encoding="utf-8"))
    assert re.search(r"name:\s*'PUBLIC_BASE_URL',\s*value:\s*publicBaseUrl\b", bicep)
    env_example = (root / "backend" / ".env.example").read_text(encoding="utf-8")
    assert re.search(r"(?m)^PUBLIC_BASE_URL=", env_example)
    assert "PUBLIC_BASE_URL" in (root / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8")
