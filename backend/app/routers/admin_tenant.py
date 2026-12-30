"""Admin tenant settings: read tenant, update timezone (Req 14.1, 14.2, 9.2)."""

from __future__ import annotations

from azure.core import MatchConditions
from azure.cosmos.exceptions import (
    CosmosAccessConditionFailedError,
    CosmosResourceNotFoundError,
)
from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import Repositories, get_repos
from app.domain.models import TenantUpdateIn

router = APIRouter(prefix="/api/admin/tenant", tags=["admin-tenant"])

_MAX_ATTEMPTS = 3


def _serialize(doc: dict) -> dict:
    return {
        "id": str(doc["id"]),
        "name": doc.get("name"),
        "tenant_slug": doc.get("tenant_slug"),
        "timezone": doc.get("timezone"),
    }


async def _read(repos: Repositories, admin: AdminContext) -> dict:
    tid = str(admin.tenant_id)
    try:
        return await repos.tenants.read_item(tid, tid)
    except CosmosResourceNotFoundError:
        raise HTTPException(404, "Tenant not found")


@router.get("")
async def get_tenant(
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    return _serialize(await _read(repos, admin))


@router.put("")
async def update_tenant(
    payload: TenantUpdateIn,  # invalid IANA timezone -> 422 before any write
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    tid = str(admin.tenant_id)
    for _ in range(_MAX_ATTEMPTS):
        doc = await _read(repos, admin)
        etag = doc.get("_etag")
        body = {k: v for k, v in doc.items() if k != "_etag"}
        if payload.name is not None:
            body["name"] = payload.name
        if payload.timezone is not None:
            body["timezone"] = payload.timezone
        try:
            saved = await repos.tenants.replace_item(
                tid, body, etag=etag, match_condition=MatchConditions.IfNotModified
            )
        except CosmosAccessConditionFailedError:
            continue
        except CosmosResourceNotFoundError:
            raise HTTPException(404, "Tenant not found")
        return _serialize(saved)
    raise HTTPException(409, "Tenant was modified concurrently; retry")
