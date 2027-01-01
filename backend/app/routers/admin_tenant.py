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
        "currency": doc.get("currency") or "CAD",
        "theme": doc.get("theme") or "neutral",
        "provider_label": doc.get("provider_label") or "Provider",
        "logo_url": doc.get("logo_url") or None,
        "notification_email": doc.get("notification_email") or None,
        "business_phone": doc.get("business_phone") or None,
        "business_email": doc.get("business_email") or None,
        "cancellation_cutoff_hours": (
            24
            if doc.get("cancellation_cutoff_hours") is None
            else doc["cancellation_cutoff_hours"]
        ),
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
        if payload.currency is not None:
            body["currency"] = payload.currency
        if payload.theme is not None:
            body["theme"] = payload.theme
        if payload.provider_label is not None:
            body["provider_label"] = payload.provider_label
        if "logo_url" in payload.model_fields_set:
            if payload.logo_url is None:
                body.pop("logo_url", None)
            else:
                body["logo_url"] = payload.logo_url
        if "notification_email" in payload.model_fields_set:
            if payload.notification_email is None:
                body.pop("notification_email", None)
            else:
                body["notification_email"] = payload.notification_email
        for field in ("business_phone", "business_email"):
            if field in payload.model_fields_set:
                value = getattr(payload, field)
                if value is None:
                    body.pop(field, None)
                else:
                    body[field] = value
        if payload.cancellation_cutoff_hours is not None:
            body["cancellation_cutoff_hours"] = payload.cancellation_cutoff_hours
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
