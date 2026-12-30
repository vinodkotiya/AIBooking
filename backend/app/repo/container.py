"""Narrow subset of azure.cosmos.aio.ContainerProxy used by the backend."""
from typing import AsyncIterator, Protocol

from azure.core import MatchConditions


class Container(Protocol):
    async def create_item(self, body: dict) -> dict: ...  # 409 CosmosResourceExistsError

    async def read_item(self, item: str, partition_key: str) -> dict: ...  # 404 CosmosResourceNotFoundError

    async def replace_item(
        self,
        item: str,
        body: dict,
        *,
        etag: str | None = None,
        match_condition: MatchConditions | None = None,
    ) -> dict: ...  # 412 CosmosAccessConditionFailedError

    async def delete_item(
        self,
        item: str,
        partition_key: str,
        *,
        etag: str | None = None,
        match_condition: MatchConditions | None = None,
    ) -> None: ...

    def query_items(
        self,
        query: str,
        *,
        parameters: list[dict] | None = None,
        partition_key: str | None = None,
    ) -> AsyncIterator[dict]: ...  # partition_key=None means cross-partition
