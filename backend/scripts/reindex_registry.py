"""Rebuild missing registry documents from tenants and users (repair / migration).

Env: COSMOS_ENDPOINT, COSMOS_KEY, COSMOS_DATABASE, COSMOS_EMULATOR=1.
"""
from __future__ import annotations

import argparse
import asyncio
import os

from app.db import CONTAINER_NAMES, Repositories
from scripts.init_cosmos import make_client


async def main() -> None:
    database = os.environ.get("COSMOS_DATABASE", "booking")
    async with make_client() as client:
        db = client.get_database_client(database)
        repos = Repositories(**{n: db.get_container_client(n) for n in CONTAINER_NAMES})
        await repos.registry_lookup.reindex()
        print("registry reindex complete")


def cli() -> None:
    argparse.ArgumentParser(
        description="Rebuild registry documents from tenants and users. "
        "Env: COSMOS_ENDPOINT, COSMOS_KEY, COSMOS_DATABASE, COSMOS_EMULATOR=1."
    ).parse_args()
    asyncio.run(main())


if __name__ == "__main__":
    cli()
