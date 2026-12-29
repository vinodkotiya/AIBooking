import importlib
import logging
import pkgutil
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import routers as routers_pkg
from app.config import get_settings
from azure.cosmos.exceptions import CosmosResourceNotFoundError
from app.db import build_repositories, set_repositories


logger = logging.getLogger(__name__)


def include_discovered_routers(app: FastAPI) -> None:
    """Import every module in app.routers and include its `router` attribute."""
    for mod_info in pkgutil.iter_modules(routers_pkg.__path__):
        module = importlib.import_module(f"{routers_pkg.__name__}.{mod_info.name}")
        router = getattr(module, "router", None)
        if isinstance(router, APIRouter):
            app.include_router(router)


HEALTH_PROBE_ID = "health:probe"


@asynccontextmanager
async def lifespan(app: FastAPI):
    repos, close = build_repositories(get_settings())
    try:
        try:
            # 404 on the sentinel id proves connectivity, auth and the container.
            await repos.registry.read_item(HEALTH_PROBE_ID, HEALTH_PROBE_ID)
        except CosmosResourceNotFoundError:
            pass
        except Exception:
            logger.exception("Cosmos health probe failed")
            raise
        set_repositories(repos)
        yield
    finally:
        set_repositories(None)
        await close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Booking API", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def health() -> dict:
        return {"status": "ok"}

    include_discovered_routers(app)
    return app

app = create_app()
