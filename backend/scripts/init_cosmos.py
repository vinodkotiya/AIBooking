"""Create the Cosmos database and containers (emulator / local use).

Env: COSMOS_ENDPOINT, COSMOS_KEY (optional; empty uses DefaultAzureCredential),
COSMOS_DATABASE (default "booking"), COSMOS_EMULATOR=1 (disable SSL verification).
"""
from __future__ import annotations

import argparse
import asyncio
import os

from azure.cosmos import PartitionKey
from azure.cosmos.aio import CosmosClient

from app.repo.specs import CONTAINER_SPECS


def make_client() -> CosmosClient:
    endpoint = os.environ.get("COSMOS_ENDPOINT", "")
    if not endpoint:
        raise SystemExit("COSMOS_ENDPOINT is not set")
    key = os.environ.get("COSMOS_KEY", "")
    kwargs = {}
    if os.environ.get("COSMOS_EMULATOR") == "1":
        kwargs["connection_verify"] = False
    if key:
        return CosmosClient(endpoint, credential=key, **kwargs)
    from azure.identity.aio import DefaultAzureCredential

    return CosmosClient(endpoint, credential=DefaultAzureCredential(), **kwargs)


async def main() -> None:
    database = os.environ.get("COSMOS_DATABASE", "booking")
    async with make_client() as client:
        db = await client.create_database_if_not_exists(id=database)
        for spec in CONTAINER_SPECS.values():
            kwargs = {}
            if spec.unique_keys:
                kwargs["unique_key_policy"] = {
                    "uniqueKeys": [{"paths": list(p)} for p in spec.unique_keys]
                }
            await db.create_container_if_not_exists(
                id=spec.name,
                partition_key=PartitionKey(path=spec.partition_key_path),
                **kwargs,
            )
            print(f"container ready: {spec.name}")


def cli() -> None:
    argparse.ArgumentParser(
        description="Create the Cosmos database and containers. "
        "Env: COSMOS_ENDPOINT, COSMOS_KEY, COSMOS_DATABASE, COSMOS_EMULATOR=1."
    ).parse_args()
    asyncio.run(main())


if __name__ == "__main__":
    cli()
