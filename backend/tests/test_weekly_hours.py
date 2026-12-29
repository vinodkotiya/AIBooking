"""Property test for weekly hours validation.

Feature: multi-tenant-booking-mvp, Property 19: Weekly hours validation
**Validates: Requirements 12.2, 12.3**
"""
from __future__ import annotations

import asyncio
from datetime import time

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_availability import router
from tests.conftest import make_repos
from tests.seed import seed_provider, seed_service

TENANT_A = ObjectId()

times_st = st.times().map(lambda t: t.replace(microsecond=0, tzinfo=None))
window_st = st.fixed_dictionaries(
    {
        "weekday": st.integers(min_value=-3, max_value=10),
        "start": times_st,
        "end": times_st,
    }
)


def _is_valid(w: dict) -> bool:
    return 0 <= w["weekday"] <= 6 and w["end"] > w["start"]


def _payload(windows: list[dict]) -> dict:
    return {
        "weekly_hours": [
            {"weekday": w["weekday"], "start": w["start"].isoformat(), "end": w["end"].isoformat()}
            for w in windows
        ]
    }


def _setup(kind: str):
    repos = make_repos()
    original = [{"weekday": 0, "start": "09:00:00", "end": "10:00:00"}]
    seed = seed_service if kind == "service" else seed_provider
    oid = asyncio.run(seed(repos, TENANT_A, name="x", weekly_hours=original))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(TENANT_A, ObjectId(), "admin")
    app.dependency_overrides[get_repos] = lambda: repos
    return (repos, kind), oid, original, TestClient(app)


def _stored(db, oid):
    repos, kind = db
    return asyncio.run(repos.scoped("services", TENANT_A, kind).get(oid))["weekly_hours"]

def _check(kind: str, path: str, windows: list[dict]):
    db, oid, original, client = _setup(kind)
    resp = client.put(f"/api/admin/{path}/{oid}/weekly-hours", json=_payload(windows))
    if all(_is_valid(w) for w in windows):
        assert resp.status_code == 200, resp.text
        assert len(resp.json()["weekly_hours"]) == len(windows)
        assert len(_stored(db, oid)) == len(windows)
    else:
        assert resp.status_code == 422, resp.text
        assert _stored(db, oid) == original


_cfg = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@_cfg
@given(windows=st.lists(window_st, min_size=1, max_size=3))
def test_property_19_service_weekly_hours_validation(windows):
    """Feature: multi-tenant-booking-mvp, Property 19: Weekly hours validation"""
    _check("service", "services", windows)


@_cfg
@given(windows=st.lists(window_st, min_size=1, max_size=3))
def test_property_19_provider_weekly_hours_validation(windows):
    """Feature: multi-tenant-booking-mvp, Property 19: Weekly hours validation"""
    _check("provider", "providers", windows)


def test_equal_start_and_end_rejected():
    _check("service", "services", [{"weekday": 2, "start": time(9, 0), "end": time(9, 0)}])


def test_weekday_boundaries():
    ok = [{"weekday": d, "start": time(9), "end": time(17)} for d in (0, 6)]
    _check("provider", "providers", ok)
    for d in (-1, 7):
        _check("provider", "providers", [{"weekday": d, "start": time(9), "end": time(17)}])
