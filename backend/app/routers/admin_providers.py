"""Admin provider management (Req 11.1-11.4). Providers live in `services` with kind="provider"."""

from __future__ import annotations

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import Repositories, get_repos
from app.domain.models import ProviderIn
from app.tenancy.repository import Cond, TenantScopedRepository

router = APIRouter(prefix="/api/admin/providers", tags=["admin-providers"])


def _oid(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise HTTPException(404, "Provider not found")
    return ObjectId(value)


def _repo(admin: AdminContext, repos: Repositories) -> TenantScopedRepository:
    return repos.scoped("services", admin.tenant_id, kind="provider")


def _serialize(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "name": doc.get("name"),
        "image_url": doc.get("image_url"),
        "weekly_hours": doc.get("weekly_hours", []),
    }


@router.get("")
async def list_providers(
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> list[dict]:
    docs = await _repo(admin, repos).list()
    return [_serialize(d) for d in docs]


@router.post("", status_code=201)
async def create_provider(
    payload: ProviderIn,  # empty name -> 422
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    repo = _repo(admin, repos)
    new_id = await repo.insert(
        {"name": payload.name, "image_url": payload.image_url, "weekly_hours": []}
    )
    return _serialize(await repo.get(new_id))


@router.put("/{provider_id}")
async def update_provider(
    provider_id: str,
    payload: ProviderIn,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> dict:
    repo = _repo(admin, repos)
    oid = _oid(provider_id)
    if not await repo.update(oid, {"name": payload.name, "image_url": payload.image_url}):
        raise HTTPException(404, "Provider not found")
    return _serialize(await repo.get(oid))


@router.delete("/{provider_id}", status_code=204)
async def delete_provider(
    provider_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
) -> None:
    repo = _repo(admin, repos)
    oid = _oid(provider_id)
    if await repo.get(oid) is None:
        raise HTTPException(404, "Provider not found")
    service_repo = repos.scoped("services", admin.tenant_id, kind="service")
    if await service_repo.list([Cond("provider_id", "=", oid)]):
        raise HTTPException(409, "Provider is referenced by a service")
    await repo.delete(oid)
