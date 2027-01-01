"""In-memory stand-in for azure.cosmos.aio ContainerProxy (Container protocol)."""
from __future__ import annotations

import asyncio
import copy
import re
import time
import uuid
from typing import Any, AsyncIterator, Sequence

from azure.core import MatchConditions
from azure.cosmos.exceptions import (
    CosmosAccessConditionFailedError,
    CosmosResourceExistsError,
    CosmosResourceNotFoundError,
)

from app.repo.specs import CONTAINER_SPECS, ContainerSpec

_SYSTEM_FIELDS = ("_rid", "_self", "_attachments")

_QUERY_RE = re.compile(
    r"^\s*SELECT\s+\*\s+FROM\s+c"
    r"(?:\s+WHERE\s+(?P<where>.+?))?"
    r"(?:\s+ORDER\s+BY\s+c\.(?P<ofield>\w+)(?:\s+(?P<odir>ASC|DESC))?)?\s*$",
    re.IGNORECASE | re.DOTALL,
)
_CMP_RE = re.compile(r"^(?:c\.(\w+)|LOWER\(\s*c\.(\w+)\s*\))\s*(!=|<=|>=|=|<|>)\s*(@\w+)$")
_IN_RE = re.compile(r"^c\.(\w+)\s+IN\s*\(\s*(@\w+(?:\s*,\s*@\w+)*)\s*\)$", re.IGNORECASE)
_OPS = {
    "=": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


def _err(cls, status: int, message: str):
    return cls(status_code=status, message=message)


class Fake_Container:
    def __init__(
        self,
        partition_key_path: str = "/tenant_id",
        unique_keys: Sequence[Sequence[str]] = (),
    ) -> None:
        self.pk_field = partition_key_path.lstrip("/")
        self.unique_keys = [tuple(p.lstrip("/") for p in k) for k in unique_keys]
        self._data: dict[str, dict[str, dict]] = {}
        self.calls: list[tuple[str, str | None]] = []
        self._counts: dict[str, int] = {}
        self._faults: list[tuple[str, int, BaseException]] = []

    # ---- fault injection -------------------------------------------------
    def fail_on(self, op: str, nth: int, exc: BaseException) -> None:
        """Raise exc on the nth (1-based) call of op, counted from now."""
        self._faults.append((op, self._counts.get(op, 0) + nth, exc))

    async def _begin(self, op: str, partition_key: str | None) -> None:
        self.calls.append((op, partition_key))
        self._counts[op] = self._counts.get(op, 0) + 1
        await asyncio.sleep(0)
        for f in list(self._faults):
            if f[0] == op and f[1] == self._counts[op]:
                self._faults.remove(f)
                raise f[2]

    # ---- helpers ---------------------------------------------------------
    @staticmethod
    def _stamp(item: dict) -> dict:
        item["_etag"] = f'"{uuid.uuid4()}"'
        item["_ts"] = int(time.time())
        return item

    def _pk_of(self, body: dict) -> str:
        if self.pk_field not in body or body[self.pk_field] is None:
            raise ValueError(f"item is missing partition key property {self.pk_field!r}")
        return str(body[self.pk_field])

    def _check_unique(self, pk: str, body: dict, exclude_id: str | None = None) -> None:
        for key in self.unique_keys:
            val = tuple(body.get(f) for f in key)
            for other_id, other in self._data.get(pk, {}).items():
                if other_id == exclude_id:
                    continue
                if tuple(other.get(f) for f in key) == val:
                    raise _err(CosmosResourceExistsError, 409, "Unique index constraint violation.")

    def _get(self, item: str, pk: str) -> dict:
        found = self._data.get(str(pk), {}).get(item)
        if found is None:
            raise _err(CosmosResourceNotFoundError, 404, "Entity with the specified id does not exist in the system.")
        return found

    @staticmethod
    def _check_etag(stored: dict, etag: str | None, match_condition: MatchConditions | None) -> None:
        if match_condition == MatchConditions.IfNotModified and etag != stored.get("_etag"):
            raise _err(CosmosAccessConditionFailedError, 412, "Precondition failed.")

    # ---- Container protocol ----------------------------------------------
    async def create_item(self, body: dict) -> dict:
        pk = self._pk_of(body)
        await self._begin("create_item", pk)
        if "id" not in body:
            raise ValueError("item is missing id")
        if body["id"] in self._data.get(pk, {}):
            raise _err(CosmosResourceExistsError, 409, "Entity with the specified id already exists in the system.")
        self._check_unique(pk, body)
        item = copy.deepcopy(body)
        for f in _SYSTEM_FIELDS:
            item.pop(f, None)
        self._stamp(item)
        self._data.setdefault(pk, {})[item["id"]] = item
        return copy.deepcopy(item)

    async def read_item(self, item: str, partition_key: str) -> dict:
        await self._begin("read_item", str(partition_key))
        return copy.deepcopy(self._get(item, partition_key))

    async def replace_item(
        self,
        item: str,
        body: dict,
        *,
        etag: str | None = None,
        match_condition: MatchConditions | None = None,
    ) -> dict:
        pk = self._pk_of(body)
        await self._begin("replace_item", pk)
        stored = self._get(item, pk)
        self._check_etag(stored, etag, match_condition)
        self._check_unique(pk, body, exclude_id=item)
        new = copy.deepcopy(body)
        new["id"] = item
        for f in _SYSTEM_FIELDS:
            new.pop(f, None)
        self._stamp(new)
        self._data[pk][item] = new
        return copy.deepcopy(new)

    async def delete_item(
        self,
        item: str,
        partition_key: str,
        *,
        etag: str | None = None,
        match_condition: MatchConditions | None = None,
    ) -> None:
        await self._begin("delete_item", str(partition_key))
        stored = self._get(item, partition_key)
        self._check_etag(stored, etag, match_condition)
        del self._data[str(partition_key)][item]

    # ---- queries ---------------------------------------------------------
    @staticmethod
    def _parse(query: str, parameters: list[dict] | None):
        m = _QUERY_RE.match(query)
        if not m:
            raise NotImplementedError(f"Unsupported query: {query!r}")
        params = {p["name"]: p["value"] for p in (parameters or [])}

        def param(name: str) -> Any:
            if name not in params:
                raise NotImplementedError(f"Missing query parameter {name}")
            return params[name]

        conds: list = []
        if m.group("where"):
            for part in re.split(r"\s+AND\s+", m.group("where"), flags=re.IGNORECASE):
                part = part.strip()
                cm = _CMP_RE.match(part)
                if cm:
                    field = cm.group(1) or f"lower:{cm.group(2)}"
                    conds.append((field, cm.group(3), param(cm.group(4))))
                    continue
                im = _IN_RE.match(part)
                if im:
                    vals = [param(n.strip()) for n in im.group(2).split(",")]
                    conds.append((im.group(1), "IN", vals))
                    continue
                raise NotImplementedError(f"Unsupported condition: {part!r}")
        order = None
        if m.group("ofield"):
            order = (m.group("ofield"), (m.group("odir") or "ASC").upper())
        return conds, order

    @staticmethod
    def _matches(doc: dict, conds: list) -> bool:
        for field, op, val in conds:
            lower = field.startswith("lower:")
            if lower:
                field = field[len("lower:"):]
            if field not in doc:
                return False
            cur = doc[field]
            if lower:
                if not isinstance(cur, str):
                    return False
                cur = cur.lower()
            if op == "IN":
                if cur not in val:
                    return False
            else:
                try:
                    if not _OPS[op](cur, val):
                        return False
                except TypeError:
                    return False
        return True

    async def query_items(
        self,
        query: str,
        *extra: Any,
        parameters: list[dict] | None = None,
        partition_key: str | None = None,
    ) -> AsyncIterator[dict]:
        # Mirror azure.cosmos add_args_to_kwargs(["query"], ...): only `query` may be positional.
        if extra:
            raise ValueError(
                f"Positional argument is out of range. Expected 1 arguments, "
                f"but got {1 + len(extra)} instead. Please review argument list in API documentation."
            )
        pk = None if partition_key is None else str(partition_key)
        await self._begin("query_items", pk)
        conds, order = self._parse(query, parameters)
        parts = self._data.values() if pk is None else [self._data.get(pk, {})]
        rows = [d for p in parts for d in p.values() if self._matches(d, conds)]
        if order:
            field, direction = order
            rows = [r for r in rows if field in r] + [r for r in rows if field not in r]
            present = [r for r in rows if field in r]
            absent = [r for r in rows if field not in r]
            present.sort(key=lambda r: r[field], reverse=(direction == "DESC"))
            rows = present + absent
        for r in rows:
            yield copy.deepcopy(r)


def make_fake_container(spec: ContainerSpec | str) -> Fake_Container:
    if isinstance(spec, str):
        spec = CONTAINER_SPECS[spec]
    return Fake_Container(spec.partition_key_path, spec.unique_keys)
