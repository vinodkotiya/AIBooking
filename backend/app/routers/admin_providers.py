"""Admin provider management. Providers live in `services` with kind="provider"."""

from __future__ import annotations

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import Repositories, get_repos
from app.domain.models import Provider, ProviderIn
from app.domain.schema import sort_providers
from app.tenancy.repository import Cond, TenantScopedRepository, parse_or_skip

router = APIRouter(prefix="/api/admin/providers", tags=["admin-providers"])


def _oid(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise HTTPException(404, "Provider not found")
    return ObjectId(value)


def _repo(admin: AdminContext, repos: Repositories) -> TenantScopedRepository:
    return repos.scoped("services", admin.tenant_id, kind="provider")


def _serialize(model: Provider, service_count: int | None = None) -> dict:
    out = {
        "id": str(model.id),
        "name": model.name,
        "image_url": model.image_url,
        "description": model.description,
        "buffer_minutes": model.buffer_minutes,
        "weekly_hours": [w.model_dump(mode="json") for w in model.weekly_hours],
        "contact_email": model.contact_email,
        "contact_phone": model.contact_phone,
        "active": model.active,
        "display_order": model.display_order or 0,
        "booking_count": model.booking_count or 0,
    }
    if service_count is not None:
        out["service_count"] = service_count
    return out


async def _service_count(admin: AdminContext, repos: Repositories, provider_id: ObjectId) -> int:
    docs = await repos.scoped("services", admin.tenant_id, kind="service").list(
        [Cond("provider_id", "=", provider_id)]
    )
    return len(docs)


async def _load(admin: AdminContext, repos: Repositories, provider_id: str) -> Provider:
    doc = await _repo(admin, repos).get(_oid(provider_id))
    model = parse_or_skip(Provider, doc) if doc is not None else None
    if model is None:
        raise HTTPException(404, "Provider not found")
    return model


@router.get("")
async def list_providers(
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> list[dict]:
    providers = [m for m in (parse_or_skip(Provider, d) for d in await _repo(admin, repos).list()) if m]
    services = await repos.scoped("services", admin.tenant_id, kind="service").list()
    counts: dict[ObjectId, int] = {}
    for s in services:
        pid = s.get("provider_id")
        counts[pid] = counts.get(pid, 0) + 1
    ordered = sort_providers([p.model_dump(by_alias=True) | {"id": p.id} for p in providers])
    by_id = {p.id: p for p in providers}
    return [_serialize(by_id[d["id"]], counts.get(d["id"], 0)) for d in ordered]


@router.post("", status_code=201)
async def create_provider(
    payload: ProviderIn,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    display_order = payload.display_order
    if display_order is None:
        existing = await _repo(admin, repos).list()
        orders = [int(d.get("display_order") or 0) for d in existing]
        display_order = max(orders) + 10 if orders else 0
    new = Provider(
        tenant_id=admin.tenant_id,
        display_order=display_order,
        booking_count=payload.booking_count or 0,
        **payload.model_dump(exclude_none=False, exclude={"display_order", "booking_count"}),
    )
    new_id = await _repo(admin, repos).insert(_domain_doc(new))
    return _serialize(await _load(admin, repos, str(new_id)), 0)


def _domain_doc(model: Provider) -> dict:
    """Domain-typed dict (ObjectId/time objects) for the repo, which encodes via the codec."""
    data = model.model_dump(by_alias=True)
    data.pop("tenant_id", None)
    data.pop("kind", None)
    return data


@router.get("/{provider_id}")
async def get_provider(
    provider_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    model = await _load(admin, repos, provider_id)
    return _serialize(model, await _service_count(admin, repos, model.id))


@router.put("/{provider_id}")
async def update_provider(
    provider_id: str,
    payload: ProviderIn,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    model = await _load(admin, repos, provider_id)
    patch = payload.model_dump(exclude={"display_order", "booking_count"})
    if payload.display_order is not None:
        patch["display_order"] = payload.display_order
    if payload.booking_count is not None:
        patch["booking_count"] = payload.booking_count
    if not await _repo(admin, repos).update(model.id, patch):
        raise HTTPException(404, "Provider not found")
    updated = await _load(admin, repos, provider_id)
    return _serialize(updated, await _service_count(admin, repos, updated.id))


async def _set_active(provider_id: str, active: bool, admin: AdminContext, repos: Repositories) -> dict:
    model = await _load(admin, repos, provider_id)
    if not await _repo(admin, repos).update(model.id, {"active": active}):
        raise HTTPException(404, "Provider not found")
    updated = await _load(admin, repos, provider_id)
    return _serialize(updated, await _service_count(admin, repos, updated.id))


@router.post("/{provider_id}/deactivate")
async def deactivate_provider(
    provider_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    return await _set_active(provider_id, False, admin, repos)


@router.post("/{provider_id}/activate")
async def activate_provider(
    provider_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    return await _set_active(provider_id, True, admin, repos)
