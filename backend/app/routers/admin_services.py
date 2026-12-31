"""Admin service management: each service belongs to a provider of the caller's tenant."""
from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import Repositories, get_repos
from app.domain.models import Service, ServiceIn
from app.tenancy.repository import Cond, TenantScopedRepository, parse_or_skip

router = APIRouter(prefix="/api/admin/services", tags=["admin-services"])

_PROTECTED = ("_id", "tenant_id", "kind", "active")


def _services(repos: Repositories, admin: AdminContext) -> TenantScopedRepository:
    return repos.scoped("services", admin.tenant_id, kind="service")


def _providers(repos: Repositories, admin: AdminContext) -> TenantScopedRepository:
    return repos.scoped("services", admin.tenant_id, kind="provider")


def _parse_id(raw: str, what: str = "Service") -> ObjectId:
    if not ObjectId.is_valid(raw):
        raise HTTPException(status_code=404, detail=f"{what} not found")
    return ObjectId(raw)


def _out(doc: dict[str, Any]) -> dict[str, Any]:
    return Service.from_document(doc).model_dump(mode="json")


async def _require_provider(repos: Repositories, admin: AdminContext, provider_id: ObjectId) -> None:
    if await _providers(repos, admin).get(provider_id) is None:
        raise HTTPException(status_code=404, detail="Provider not found")


async def _get_or_404(repo: TenantScopedRepository, oid: ObjectId) -> dict[str, Any]:
    doc = await repo.get(oid)
    if doc is None or parse_or_skip(Service, doc) is None:
        raise HTTPException(status_code=404, detail="Service not found")
    return doc


@router.get("")
async def list_services(
    provider_id: str | None = None,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    where: list[Cond] = []
    if provider_id is not None:
        pid = _parse_id(provider_id, "Provider")
        await _require_provider(repos, admin, pid)
        where.append(Cond("provider_id", "=", pid))
    docs = await _services(repos, admin).list(where)
    out = []
    for d in docs:
        svc = parse_or_skip(Service, d)
        if svc is not None:
            out.append(svc.model_dump(mode="json"))
    return out


@router.post("", status_code=201)
async def create_service(
    body: ServiceIn,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    await _require_provider(repos, admin, body.provider_id)
    repo = _services(repos, admin)
    svc = Service(tenant_id=admin.tenant_id, **body.model_dump())
    doc = svc.model_dump(by_alias=True)
    doc.pop("_id", None)
    doc.pop("tenant_id", None)
    doc.pop("kind", None)
    new_id = await repo.insert(doc)
    return _out(await repo.get(new_id))


@router.get("/{service_id}")
async def get_service(
    service_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    doc = await _get_or_404(_services(repos, admin), _parse_id(service_id))
    return _out(doc)


@router.put("/{service_id}")
async def update_service(
    service_id: str,
    body: ServiceIn,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    oid = _parse_id(service_id)
    repo = _services(repos, admin)
    existing = await _get_or_404(repo, oid)
    await _require_provider(repos, admin, body.provider_id)
    svc = Service(
        id=oid, tenant_id=admin.tenant_id, active=existing.get("active", True), **body.model_dump()
    )
    patch = {k: v for k, v in svc.model_dump(by_alias=True).items() if k not in _PROTECTED}
    if not await repo.update(oid, patch):
        raise HTTPException(status_code=404, detail="Service not found")
    return _out(await repo.get(oid))


async def _set_active(service_id: str, active: bool, admin: AdminContext, repos: Repositories):
    oid = _parse_id(service_id)
    repo = _services(repos, admin)
    if not await repo.update(oid, {"active": active}):
        raise HTTPException(status_code=404, detail="Service not found")
    return _out(await repo.get(oid))


@router.post("/{service_id}/deactivate")
async def deactivate_service(
    service_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    """Set active=false. Bookings are never read or touched."""
    return await _set_active(service_id, False, admin, repos)


@router.post("/{service_id}/activate")
async def activate_service(
    service_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    return await _set_active(service_id, True, admin, repos)
