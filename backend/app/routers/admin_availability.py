"""Admin weekly hours and availability entries (Requirements 12.1-12.5, 9.4)."""
from __future__ import annotations

from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.auth.dependencies import AdminContext, get_current_admin
from app.db import Repositories, get_repos
from app.domain.models import AvailabilityEntry, AvailabilityEntryIn, WeeklyWindowModel
from app.tenancy.repository import TenantScopedRepository

router = APIRouter(prefix="/api/admin", tags=["admin-availability"])


class WeeklyHoursIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    weekly_hours: list[WeeklyWindowModel] = Field(default_factory=list)


def _parse_id(raw: str, what: str) -> ObjectId:
    if not ObjectId.is_valid(raw):
        raise HTTPException(status_code=404, detail=f"{what} not found")
    return ObjectId(raw)


def _owner_repo(
    repos: Repositories, admin: AdminContext, kind: str
) -> TenantScopedRepository:
    return repos.scoped("services", admin.tenant_id, kind=kind)


def _availability(repos: Repositories, admin: AdminContext) -> TenantScopedRepository:
    return repos.scoped("availability", admin.tenant_id)


def _out(doc: dict[str, Any]) -> dict[str, Any]:
    return AvailabilityEntry.from_document(doc).model_dump(mode="json")


async def _set_weekly_hours(
    kind: str, raw_id: str, body: WeeklyHoursIn, admin: AdminContext, repos: Repositories
):
    what = "Service" if kind == "service" else "Provider"
    oid = _parse_id(raw_id, what)
    repo = _owner_repo(repos, admin, kind)
    hours = [
        {"weekday": w.weekday, "start": w.start.isoformat(), "end": w.end.isoformat()}
        for w in body.weekly_hours
    ]
    if not await repo.update(oid, {"weekly_hours": hours}):
        raise HTTPException(status_code=404, detail=f"{what} not found")
    return {"weekly_hours": [w.model_dump(mode="json") for w in body.weekly_hours]}


@router.put("/services/{service_id}/weekly-hours")
async def put_service_weekly_hours(
    service_id: str,
    body: WeeklyHoursIn,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    return await _set_weekly_hours("service", service_id, body, admin, repos)


@router.put("/providers/{provider_id}/weekly-hours")
async def put_provider_weekly_hours(
    provider_id: str,
    body: WeeklyHoursIn,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    return await _set_weekly_hours("provider", provider_id, body, admin, repos)


@router.get("/availability")
async def list_availability(
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    docs = await _availability(repos, admin).list()
    return [_out(d) for d in docs]


@router.post("/availability", status_code=201)
async def create_availability(
    body: AvailabilityEntryIn,
    admin: AdminContext = Depends(get_current_admin),
    repos: Repositories = Depends(get_repos),
):
    if body.service_id is not None:
        owner = await _owner_repo(repos, admin, "service").get(body.service_id)
    else:
        owner = await _owner_repo(repos, admin, "provider").get(body.provider_id)
    if owner is None:
        raise HTTPException(status_code=422, detail="Owner not found for this tenant")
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
