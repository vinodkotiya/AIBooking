"""Structure tests for .github/workflows/deploy.yml (Requirements 7.1-7.5)."""
import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "deploy.yml"


@pytest.fixture(scope="module")
def raw() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def wf(raw):
    return yaml.safe_load(raw)


def _needs(job) -> list:
    n = job.get("needs", [])
    return [n] if isinstance(n, str) else list(n)


def test_triggers_on_push_to_main(wf):
    triggers = wf.get("on", wf.get(True))
    assert triggers is not None
    assert "push" in triggers
    assert "main" in triggers["push"]["branches"]


def test_jobs_exist(wf):
    for name in ("test", "deploy-backend", "deploy-frontend"):
        assert name in wf["jobs"]


@pytest.mark.parametrize("job", ["deploy-backend", "deploy-frontend"])
def test_deploy_jobs_need_test(wf, job):
    assert "test" in _needs(wf["jobs"][job])


def test_no_literal_credentials(raw, wf):
    assert re.search(r"azure_static_web_apps_api_token:\s*\$\{\{\s*secrets\.AZURE_STATIC_WEB_APPS_API_TOKEN\s*\}\}", raw)
    login = next(s for s in wf["jobs"]["deploy-backend"]["steps"] if str(s.get("uses", "")).startswith("azure/login"))
    for key in ("client-id", "tenant-id", "subscription-id"):
        assert re.fullmatch(r"\$\{\{\s*secrets\.\w+\s*\}\}", login["with"][key])
    # every credential-like key must reference secrets.*
    for m in re.finditer(r"(?im)^\s*[\w-]*(?<!id-)(token|password|secret|client-id|subscription-id)[\w-]*:\s*(.+)$", raw):
        assert "secrets." in m.group(2), m.group(0)


def test_frontend_build_env_api_base_url(wf):
    steps = wf["jobs"]["deploy-frontend"]["steps"]
    build = [s for s in steps if "npm run build" in str(s.get("run", ""))]
    assert build
    assert re.fullmatch(r"\$\{\{\s*vars\.API_BASE_URL\s*\}\}", build[0]["env"]["VITE_API_BASE_URL"])
    for name in ("VITE_ENTRA_AUTHORITY", "VITE_ENTRA_API_SCOPE"):
        assert re.fullmatch(r"\$\{\{\s*vars\.[A-Z_]+\s*\}\}", build[0]["env"][name])
