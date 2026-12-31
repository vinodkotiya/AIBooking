import importlib
import logging
import pkgutil
from contextlib import asynccontextmanager

from azure.core.exceptions import (
    ClientAuthenticationError,
    ServiceRequestError,
    ServiceResponseError,
)
from azure.cosmos.exceptions import CosmosHttpResponseError
from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import routers as routers_pkg
from app.config import get_settings
from azure.cosmos.exceptions import CosmosResourceNotFoundError
from app.db import build_repositories, set_repositories
from app.email.notify import register_confirmation_listener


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
    unregister = None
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
        unregister = register_confirmation_listener(repos)
        yield
    finally:
        if unregister is not None:
            unregister()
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

    register_exception_handlers(app)
    include_discovered_routers(app)
    return app


_PASSTHROUGH_STATUSES = {404, 409, 412}


def register_exception_handlers(app: FastAPI) -> None:
    """Map Azure infrastructure failures to a logged JSON 503.

    HTTPException and RequestValidationError keep Starlette/FastAPI defaults.
    A handler cannot re-raise, so a CosmosHttpResponseError with status 404/409/412
    (normally caught by routes) that still escapes gets the same outcome as before
    (HTTP 500), but as JSON and logged, instead of a plain-text body.
    """

    async def _service_unavailable(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Upstream failure on %s %s: %s", request.method, request.url.path, type(exc).__name__
        )
        return JSONResponse(
            status_code=503, content={"detail": "Service temporarily unavailable"}
        )

    async def _cosmos_http(request: Request, exc: Exception) -> JSONResponse:
        if getattr(exc, "status_code", None) in _PASSTHROUGH_STATUSES:
            logger.exception(
                "Unhandled Cosmos %s on %s %s", exc.status_code, request.method, request.url.path
            )
            return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})
        return await _service_unavailable(request, exc)

    app.add_exception_handler(ClientAuthenticationError, _service_unavailable)
    app.add_exception_handler(ServiceRequestError, _service_unavailable)
    app.add_exception_handler(ServiceResponseError, _service_unavailable)
    app.add_exception_handler(CosmosHttpResponseError, _cosmos_http)

app = create_app()
