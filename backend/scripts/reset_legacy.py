"""Remove legacy (pre schema_version 2) documents and ensure every tenant has a provider.

Usage: python -m scripts.reset_legacy [--confirm]

Dry run by default: reports per-tenant legacy counts and deletes or creates nothing.
With --confirm: deletes legacy services, availability and bookings (and the slot claims of the
deleted bookings) and creates an Owner provider for each tenant that has none. Documents already
in the new shape are never touched. Tenants without a ``currency`` field are left as is.

Env: COSMOS_ENDPOINT, COSMOS_KEY, COSMOS_DATABASE, COSMOS_EMULATOR=1 (same as init_cosmos.py).
Exit code is 1 if any per-document error occurred.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from dataclasses import dataclass, field

from bson import ObjectId

from app.db import CONTAINER_NAMES, Repositories
from app.domain.models import Provider
from app.repo.codec import from_item

logger = logging.getLogger("reset_legacy")

SCHEMA_VERSION = 2
COLLECTIONS = ("services", "availability", "bookings")


@dataclass
class TenantReport:
    tenant_id: str
    legacy: dict[str, int] = field(default_factory=lambda: {c: 0 for c in COLLECTIONS})
    deleted: dict[str, int] = field(default_factory=lambda: {c: 0 for c in COLLECTIONS})
    claims_found: int = 0
    claims_deleted: int = 0
    provider_created: bool = False
    would_create_provider: bool = False
    errors: int = 0


def _is_legacy(doc: dict) -> bool:
    return doc.get("schema_version") != SCHEMA_VERSION


def _tid(tenant: dict) -> ObjectId:
    return tenant["_id"] if "_id" in tenant else tenant["tenant_id"]


async def _legacy_docs(repos: Repositories, name: str, tenant_id: ObjectId) -> list[dict]:
    # current_only=False opts out of the legacy filter so old documents are visible.
    docs = await repos.scoped(name, tenant_id, current_only=False).list()
    return [d for d in docs if _is_legacy(d) and d.get("kind") != "provider"]


async def _delete(container, doc_id, pk: str, report: TenantReport, what: str) -> bool:
    try:
        await container.delete_item(str(doc_id), pk)
        return True
    except Exception as exc:  # per-document: log, count, continue
        report.errors += 1
        logger.error("failed to delete %s %s in tenant %s: %s", what, doc_id, pk, exc)
        return False


async def _claims_for(repos: Repositories, pk: str, booking_ids: set[str]) -> list[str]:
    if not booking_ids:
        return []
    ids: list[str] = []
    async for c in repos.slot_claims.query_items(
        query="SELECT * FROM c", parameters=[], partition_key=pk
    ):
        if str(c.get("booking_id")) in booking_ids:
            ids.append(c["id"])
    return ids


def _owner_name(tenant: dict, users: list[dict]) -> str:
    for u in users:
        email = u.get("email")
        if email:
            local = str(email).split("@", 1)[0].strip()
            if local:
                return local
    return str(tenant.get("name") or "Owner")


async def reset_tenant(repos: Repositories, tenant: dict, confirm: bool) -> TenantReport:
    tid = _tid(tenant)
    pk = str(tid)
    report = TenantReport(tenant_id=pk)

    legacy_bookings: set[str] = set()
    for name in COLLECTIONS:
        try:
            docs = await _legacy_docs(repos, name, tid)
        except Exception as exc:
            report.errors += 1
            logger.error("failed to read %s of tenant %s: %s", name, pk, exc)
            continue
        report.legacy[name] = len(docs)
        container = getattr(repos, name)
        deleted_ids: list[str] = []
        for d in docs:
            if confirm and await _delete(container, d["_id"], pk, report, name):
                report.deleted[name] += 1
                deleted_ids.append(str(d["_id"]))
            elif not confirm:
                deleted_ids.append(str(d["_id"]))
        if name == "bookings":
            legacy_bookings = set(deleted_ids)

    try:
        claim_ids = await _claims_for(repos, pk, legacy_bookings)
    except Exception as exc:
        report.errors += 1
        claim_ids = []
        logger.error("failed to read slot claims of tenant %s: %s", pk, exc)
    report.claims_found = len(claim_ids)
    if confirm:
        for cid in claim_ids:
            if await _delete(repos.slot_claims, cid, pk, report, "slot claim"):
                report.claims_deleted += 1

    try:
        providers = await repos.scoped("services", tid, "provider").list()
        if not providers:
            if confirm:
                users = [
                    from_item(u)
                    async for u in repos.users.query_items(
                        query="SELECT * FROM c", parameters=[], partition_key=pk
                    )
                ]
                provider = Provider(tenant_id=tid, name=_owner_name(tenant, users))
                await repos.scoped("services", tid, "provider").insert(
                    provider.model_dump(by_alias=True)
                )
                report.provider_created = True
            else:
                report.would_create_provider = True
    except Exception as exc:
        report.errors += 1
        logger.error("failed to ensure owner provider for tenant %s: %s", pk, exc)
    return report


async def reset_all(repos: Repositories, confirm: bool) -> list[TenantReport]:
    reports: list[TenantReport] = []
    async for item in repos.tenants.query_items(query="SELECT * FROM c"):
        tenant = from_item(item)
        try:
            reports.append(await reset_tenant(repos, tenant, confirm))
        except Exception as exc:
            r = TenantReport(tenant_id=str(item.get("id")), errors=1)
            logger.error("tenant %s failed: %s", item.get("id"), exc)
            reports.append(r)
    return reports


def format_report(reports: list[TenantReport], confirm: bool) -> str:
    verb = "deleted" if confirm else "legacy"
    lines = [("CONFIRMED RUN" if confirm else "DRY RUN (no changes; pass --confirm to delete)")]
    totals = {c: 0 for c in COLLECTIONS}
    for r in reports:
        counts = r.deleted if confirm else r.legacy
        for c in COLLECTIONS:
            totals[c] += counts[c]
        provider = (
            "owner provider created" if r.provider_created
            else "would create owner provider" if r.would_create_provider
            else "provider ok"
        )
        claims = r.claims_deleted if confirm else r.claims_found
        lines.append(
            f"tenant {r.tenant_id}: "
            + ", ".join(f"{c} {verb}={counts[c]}" for c in COLLECTIONS)
            + f", slot_claims {verb}={claims}; {provider}; errors={r.errors}"
        )
    lines.append(
        f"TOTAL {len(reports)} tenants: "
        + ", ".join(f"{c} {verb}={totals[c]}" for c in COLLECTIONS)
        + f"; errors={sum(r.errors for r in reports)}"
    )
    return "\n".join(lines)


def exit_code(reports: list[TenantReport]) -> int:
    return 1 if any(r.errors for r in reports) else 0


async def main(confirm: bool) -> int:
    from scripts.init_cosmos import make_client

    database = os.environ.get("COSMOS_DATABASE", "booking")
    async with make_client() as client:
        db = client.get_database_client(database)
        repos = Repositories(**{n: db.get_container_client(n) for n in CONTAINER_NAMES})
        reports = await reset_all(repos, confirm)
    print(format_report(reports, confirm))
    return exit_code(reports)


def cli(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Delete legacy documents and ensure each tenant has an Owner provider. "
        "Dry run unless --confirm. Env: COSMOS_ENDPOINT, COSMOS_KEY, COSMOS_DATABASE, COSMOS_EMULATOR=1."
    )
    parser.add_argument("--confirm", action="store_true", help="perform the deletions and creations")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    sys.exit(asyncio.run(main(args.confirm)))


if __name__ == "__main__":
    cli()
