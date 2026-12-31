"""Property test for PUT /api/admin/tenant validation.

Feature: self-service-signin, Property 11: Tenant update validation leaves tenant unchanged on rejection
**Validates: Requirements 8.6, 11.5, 11.6, 11.7**
"""
from __future__ import annotations

import asyncio
from zoneinfo import ZoneInfo, available_timezones

from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import get_repos
from app.routers.admin_tenant import router
from tests.conftest import make_repos
from tests.seed import seed_tenant

VALID_ZONES = sorted(available_timezones())
INITIAL = {"name": "Initial Name", "tenant_slug": "initial-slug", "timezone": "Europe/Paris"}


def _tz_is_valid(s: str) -> bool:
    try:
        ZoneInfo(s)
        return True
    except Exception:
        return False


_text = st.text(alphabet=st.characters(blacklist_categories=("Cs", "Cc")), max_size=130)
_names = st.one_of(
    st.just(""),
    st.text(alphabet=" \t\n", max_size=5),
    st.text(alphabet="abc XYZ", min_size=1, max_size=100),
    st.text(alphabet="ab", min_size=101, max_size=120),
    st.text(alphabet="ab", min_size=100, max_size=100),
    st.builds(lambda s: f"  {s}  ", st.text(alphabet="ab", min_size=1, max_size=100)),
    _text,
)
_zones = st.one_of(
    st.sampled_from(VALID_ZONES),
    st.sampled_from(VALID_ZONES).map(lambda z: z + "x"),
    st.sampled_from(["", " ", "..", "Mars/Base", "UTC+5", "../etc/passwd"]),
    _text,
)
_extras = st.fixed_dictionaries(
    {},
    optional={
        "slug": st.text(max_size=20),
        "tenant_slug": st.text(max_size=20),
        "tenant_id": st.text(max_size=30),
        "id": st.text(max_size=30),
    },
)


@st.composite
def _bodies(draw):
    body = {}
    if draw(st.booleans()):
        body["name"] = draw(st.one_of(st.none(), _names))
    if draw(st.booleans()):
        body["timezone"] = draw(st.one_of(st.none(), _zones))
    body.update(draw(_extras))
    return body


def _name_ok(n: str) -> bool:
    return 1 <= len(n.strip()) <= 100


@settings(max_examples=100, deadline=None)
@given(body=_bodies())
def test_tenant_update_validation_leaves_tenant_unchanged_on_rejection(body):
    # Feature: self-service-signin, Property 11: Tenant update validation leaves tenant unchanged on rejection
    repos = make_repos()
    tid = asyncio.run(seed_tenant(repos, INITIAL["tenant_slug"], INITIAL["timezone"], name=INITIAL["name"]))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repos] = lambda: repos
    app.dependency_overrides[get_current_admin] = lambda: AdminContext(tid, ObjectId(), "admin")
    client = TestClient(app)

    name = body.get("name")
    tz = body.get("timezone")
    present = name is not None or tz is not None
    valid = present and (name is None or _name_ok(name)) and (tz is None or _tz_is_valid(tz))

    before = asyncio.run(repos.tenants.read_item(str(tid), str(tid)))
    r = client.put("/api/admin/tenant", json=body)
    after = asyncio.run(repos.tenants.read_item(str(tid), str(tid)))

    assert after["tenant_slug"] == INITIAL["tenant_slug"]
    if valid:
        assert r.status_code == 200, r.text
        expected_name = name.strip() if name is not None else INITIAL["name"]
        expected_tz = tz if tz is not None else INITIAL["timezone"]
        assert after["name"] == expected_name
        assert after["timezone"] == expected_tz
        assert r.json()["name"] == expected_name
        assert r.json()["timezone"] == expected_tz
        assert r.json()["tenant_slug"] == INITIAL["tenant_slug"]
        assert {k: v for k, v in after.items() if k not in ("name", "timezone", "_etag", "_ts")} == {
            k: v for k, v in before.items() if k not in ("name", "timezone", "_etag", "_ts")
        }
    else:
        assert r.status_code == 422, r.text
        assert after == before
