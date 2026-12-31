"""Tenant-scoped data access on the Container protocol.

Every call passes ``partition_key=str(tenant_id)`` and writes stamp the caller's
tenant_id. Any tenant_id / kind supplied by the caller is overridden.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Sequence

from azure.core import MatchConditions
from azure.cosmos.exceptions import (
    CosmosAccessConditionFailedError,
    CosmosResourceNotFoundError,
)
from bson import ObjectId
from pydantic import ValidationError

from app.repo.codec import _encode, from_item, to_item

_FIELD_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_OPS = {"=", "!=", "<", "<=", ">", ">=", "IN"}
_PROTECTED = ("tenant_id", "_id", "id", "kind", "_etag")
_MAX_ATTEMPTS = 3
_SCHEMA_VERSION = 2  # mirrors app.domain.schema.SCHEMA_VERSION

logger = logging.getLogger(__name__)


def parse_or_skip(model, doc: dict):
    """Build ``model`` from a stored document; log and return None if it is malformed."""
    try:
        if hasattr(model, "from_document"):
            return model.from_document(doc)
        return model(**doc)
    except (ValidationError, KeyError) as exc:
        logger.warning("skipping unparseable %s document %s: %s", getattr(model, "__name__", model), doc.get("_id", doc.get("id")), exc)
        return None


@dataclass(frozen=True)
class Cond:
    field: str
    op: str
    value: Any


def _check_field(field: str) -> str:
    if not _FIELD_RE.match(field):
        raise ValueError(f"invalid field name: {field!r}")
    return "id" if field == "_id" else field


class TenantScopedRepository:
    def __init__(
        self,
        container,
        tenant_id: ObjectId,
        kind: str | None = None,
        current_only: bool = False,
    ):
        self.container = container
        self.tenant_id = tenant_id
        self.kind = kind  # "service" / "provider" for the services container
        self.current_only = current_only  # hide documents that are not schema_version 2
        self._pk = str(tenant_id)

    async def get(self, id: ObjectId) -> dict | None:
        try:
            item = await self.container.read_item(str(id), self._pk)
        except CosmosResourceNotFoundError:
            return None
        if self.kind is not None and item.get("kind") != self.kind:
            return None
        if self.current_only and item.get("schema_version") != _SCHEMA_VERSION:
            return None
        return from_item(item)

    async def list(
        self,
        where: Sequence[Cond] = (),
        order_by: tuple[str, str] | None = None,
    ) -> list[dict]:
        conds = list(where)
        if self.kind is not None:
            conds.append(Cond("kind", "=", self.kind))
        if self.current_only:
            conds.append(Cond("schema_version", "=", _SCHEMA_VERSION))
        clauses: list[str] = []
        params: list[dict] = []

        def add(value: Any) -> str:
            name = f"@p{len(params)}"
            params.append({"name": name, "value": _encode(value)})
            return name

        for c in conds:
            field = _check_field(c.field)
            if c.op not in _OPS:
                raise ValueError(f"unsupported operator: {c.op!r}")
            if c.op == "IN":
                names = ", ".join(add(v) for v in c.value)
                if not names:  # empty IN list matches nothing
                    return []
                clauses.append(f"c.{field} IN ({names})")
            else:
                clauses.append(f"c.{field} {c.op} {add(c.value)}")
        query = "SELECT * FROM c"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        if order_by is not None:
            ofield = _check_field(order_by[0])
            direction = order_by[1].upper()
            if direction not in ("ASC", "DESC"):
                raise ValueError(f"invalid order direction: {order_by[1]!r}")
            query += f" ORDER BY c.{ofield} {direction}"
        return [
            from_item(i)
            async for i in self.container.query_items(query=query, parameters=params, partition_key=self._pk)
        ]

    async def insert(self, doc: dict) -> ObjectId:
        new_doc = {k: v for k, v in doc.items() if k not in ("id", "_etag")}
        doc_id = new_doc.get("_id") or ObjectId()
        new_doc["_id"] = doc_id
        new_doc["tenant_id"] = self.tenant_id
        if self.current_only:
            new_doc.setdefault("schema_version", _SCHEMA_VERSION)
        if self.kind is not None:
            new_doc["kind"] = self.kind
        await self.container.create_item(to_item(new_doc))
        return doc_id

    async def update(self, id: ObjectId, patch: dict[str, Any]) -> bool:
        safe = {k: v for k, v in patch.items() if k not in _PROTECTED}
        for attempt in range(_MAX_ATTEMPTS):
            current = await self.get(id)
            if current is None:
                return False
            if not safe:
                return True
            etag = current.get("_etag")
            merged = {**current, **safe}
            try:
                await self.container.replace_item(
                    str(id),
                    to_item(merged),
                    etag=etag,
                    match_condition=MatchConditions.IfNotModified,
                )
                return True
            except CosmosAccessConditionFailedError:
                if attempt == _MAX_ATTEMPTS - 1:
                    raise
            except CosmosResourceNotFoundError:
                return False
        return False  # pragma: no cover

    async def delete(self, id: ObjectId) -> bool:
        if self.kind is not None and await self.get(id) is None:
            return False
        try:
            await self.container.delete_item(str(id), self._pk)
        except CosmosResourceNotFoundError:
            return False
        return True
