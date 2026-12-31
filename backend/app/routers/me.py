"""Current identity: GET /api/me (Req 5.1-5.3)."""
from __future__ import annotations

from azure.cosmos.exceptions import CosmosResourceNotFoundError
from fastapi import APIRouter, Depends

from app.auth.dependencies import find_user_for_identity, get_current_identity
from app.auth.identity import Identity
from app.db import Repositories, get_repos
from app.repo.codec import from_item

router = APIRouter(tags=["me"])


def _id_of(doc: dict) -> str:
    return str(doc.get("_id", doc.get("id")))


def serialize_user(user: dict, identity: Identity) -> dict:
    return {
        "id": _id_of(user),
        "email": user.get("email") or identity.email,
        "name": identity.name,
        "role": user.get("role", "admin"),
    }


def serialize_tenant(tenant: dict) -> dict:
    return {
        "id": _id_of(tenant),
        "name": tenant.get("name"),
        "tenant_slug": tenant.get("tenant_slug"),
        "timezone": tenant.get("timezone"),
        "currency": tenant.get("currency") or "CAD",
        "theme": tenant.get("theme") or "neutral",
        "provider_label": tenant.get("provider_label") or "Provider",
        "logo_url": tenant.get("logo_url") or None,
    }


def provisioned_body(user: dict, tenant: dict, identity: Identity) -> dict:
    return {
        "email": identity.email,
        "name": identity.name,
        "user": serialize_user(user, identity),
        "tenant": serialize_tenant(tenant),
    }


@router.get("/api/me")
async def me(
    identity: Identity = Depends(get_current_identity),
    repos: Repositories = Depends(get_repos),
) -> dict:
    user = await find_user_for_identity(repos, identity)
    if user is None:
        return {"email": identity.email, "name": identity.name, "user": None, "tenant": None}
    tid = str(user["tenant_id"])
    try:
        tenant = from_item(await repos.tenants.read_item(tid, tid))
    except CosmosResourceNotFoundError:
        return {"email": identity.email, "name": identity.name, "user": None, "tenant": None}
    return provisioned_body(user, tenant, identity)
