"""Admin service management (Requirements 10.1-10.10, 9.4)."""
from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import Repositories, get_repos
from app.domain.models import Service, ServiceIn
from app.tenancy.repository import TenantScopedRepository

router = APIRouter(prefix="/api/admin/services", tags=["admin-services"])

_PROTECTED = ("_id", "tenant_id", "kind", "active")


def _services(repos: Repositories, admin: AdminContext) -> TenantScopedRepository:
    return repos.scoped("services", admin.tenant_id, kind="service")


def _providers(repos: Repositories, admin: AdminContext) -> TenantScopedRepository:
    return repos.scoped("services", admin.tenant_id, kind="provider")


def _parse_id(raw: str) -> ObjectId:
    if not ObjectId.is_valid(raw):
        raise HTTPException(status_code=404, detail="Service not found")
    return ObjectId(raw)


def _out(doc: dict[str, Any]) -> dict[str, Any]:
    return Service.from_document(doc).model_dump(mode="json")


async def _check_provider(
    repos: Repositories, admin: AdminContext, body: ServiceIn
) -> None:
    if body.provider_id is not None:
        if await _providers(repos, admin).get(body.provider_id) is None:
            raise HTTPException(status_code=422, detail="provider_id not found for this tenant")


@router.get("")
async def list_services(
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    docs = await _services(repos, admin).list()
    return [_out(d) for d in docs]


@router.post("", status_code=201)
async def create_service(
    body: ServiceIn,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    await _check_provider(repos, admin, body)
    repo = _services(repos, admin)
    svc = Service(tenant_id=admin.tenant_id, **body.model_dump())
    doc = svc.model_dump(by_alias=True)
    doc.pop("_id", None)
    doc.pop("tenant_id", None)
    doc.pop("kind", None)
    new_id = await repo.insert(doc)
    stored = await repo.get(new_id)
    return _out(stored)


@router.get("/{service_id}")
async def get_service(
    service_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    doc = await _services(repos, admin).get(_parse_id(service_id))
    if doc is None:
        raise HTTPException(status_code=404, detail="Service not found")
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
    existing = await repo.get(oid)
    if existing is None:
        raise HTTPException(status_code=404, detail="Service not found")
    await _check_provider(repos, admin, body)
    svc = Service(
        id=oid, tenant_id=admin.tenant_id, active=existing.get("active", True), **body.model_dump()
    )
    patch = {k: v for k, v in svc.model_dump(by_alias=True).items() if k not in _PROTECTED}
    if not await repo.update(oid, patch):
        raise HTTPException(status_code=404, detail="Service not found")
    return _out(await repo.get(oid))


@router.post("/{service_id}/deactivate")
async def deactivate_service(
    service_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    """Set active=false. Bookings are never touched."""
    oid = _parse_id(service_id)
    repo = _services(repos, admin)
    if not await repo.update(oid, {"active": False}):
        raise HTTPException(status_code=404, detail="Service not found")
    return _out(await repo.get(oid))
