"""Admin availability entries, owned by a provider (Requirements 4.2, 4.5)."""
from __future__ import annotations

import logging
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import Repositories, get_repos
from app.domain.models import AvailabilityEntry, AvailabilityEntryIn
from app.tenancy.repository import Cond, TenantScopedRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin-availability"])


def _parse_id(raw: str, what: str) -> ObjectId:
    if not ObjectId.is_valid(raw):
        raise HTTPException(status_code=404, detail=f"{what} not found")
    return ObjectId(raw)


def _providers(repos: Repositories, admin: AdminContext) -> TenantScopedRepository:
    return repos.scoped("services", admin.tenant_id, kind="provider")


def _availability(repos: Repositories, admin: AdminContext) -> TenantScopedRepository:
    return repos.scoped("availability", admin.tenant_id)


def _out(doc: dict[str, Any]) -> dict[str, Any]:
    return AvailabilityEntry.from_document(doc).model_dump(mode="json")


@router.get("/availability")
async def list_availability(
    provider_id: str | None = None,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    where = []
    if provider_id is not None:
        where.append(Cond("provider_id", "=", _parse_id(provider_id, "Provider")))
    docs = await _availability(repos, admin).list(where)
    out = []
    for d in docs:
        try:
            out.append(_out(d))
        except ValidationError:
            logger.warning("Skipping invalid availability document %s", d.get("_id"))
    return out


@router.post("/availability", status_code=201)
async def create_availability(
    body: AvailabilityEntryIn,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    if await _providers(repos, admin).get(body.provider_id) is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    repo = _availability(repos, admin)
    entry = AvailabilityEntry(tenant_id=admin.tenant_id, **body.model_dump())
    doc = entry.model_dump(by_alias=True)
    doc.pop("_id", None)
    doc.pop("tenant_id", None)
    new_id = await repo.insert(doc)
    return _out(await repo.get(new_id))


@router.delete("/availability/{entry_id}", status_code=204)
async def delete_availability(
    entry_id: str,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    if not await _availability(repos, admin).delete(_parse_id(entry_id, "Availability entry")):
        raise HTTPException(status_code=404, detail="Availability entry not found")
