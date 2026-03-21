import logging
import logging.config
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pythonjsonlogger import jsonlogger
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from src.api.limiter import limiter
from src.api.middleware import RequestIDMiddleware
from src.api.routes import router
from src.core.config import settings
from src.domain.entities import ExternalServiceUnavailableError
from src.infrastructure.cache.redis_client import RedisCache
from src.infrastructure.database.session import async_engine
from src.infrastructure.external.dictionary_client import DictionaryApiClient
from src.infrastructure.external.metaphorpsum_client import MetaphorsumClient


def _configure_logging() -> None:
    """Set up JSON-formatted structured logging for all handlers."""
    handler = logging.StreamHandler()
    formatter = jsonlogger.JsonFormatter(
        fmt="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.DEBUG if settings.DEBUG else logging.INFO)

    # Suppress overly verbose SQLAlchemy logs unless DEBUG mode.
    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.INFO if settings.DEBUG else logging.WARNING
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """FastAPI lifespan — initialise shared resources on startup, clean up on shutdown."""
    _configure_logging()
    logger = logging.getLogger(__name__)
    logger.info("Starting %s v%s", settings.APP_NAME, settings.APP_VERSION)

    # Shared httpx clients — one connection pool per external service.
    # Pool size 12 is intentionally above TOP_WORDS_COUNT (10) to avoid
    # queuing when all 10 dictionary requests fire in parallel.
    metaphorpsum_http = httpx.AsyncClient(limits=httpx.Limits(max_connections=5))
    dictionary_http = httpx.AsyncClient(limits=httpx.Limits(max_connections=12))

    app.state.text_fetcher = MetaphorsumClient(metaphorpsum_http)
    app.state.dictionary_client = DictionaryApiClient(dictionary_http)
    app.state.redis_cache = RedisCache(settings.REDIS_URL)

    logger.info("All resources initialised")
    yield

    # Teardown
    logger.info("Shutting down — releasing resources")
    await metaphorpsum_http.aclose()
    await dictionary_http.aclose()
    await app.state.redis_cache.close()
    await async_engine.dispose()
    logger.info("Shutdown complete")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "Atlas Text Service — fetch, search, and define words from stored paragraphs."
        ),
        lifespan=lifespan,
        openapi_url="/openapi.json" if settings.DEBUG else None,
        docs_url="/docs" if settings.DEBUG else None,
        redoc_url="/redoc" if settings.DEBUG else None,
    )

    # Rate limiting — per-IP, in-memory store (single instance).
    # For multi-replica deployments, swap the default MemoryStorage for
    # slowapi's RedisStorage to share counters across pods.
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    app.add_middleware(RequestIDMiddleware)

    app.include_router(router)

    @app.exception_handler(ExternalServiceUnavailableError)
    async def external_service_handler(
        request: Request, exc: ExternalServiceUnavailableError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"error": "external_service_unavailable", "detail": str(exc)},
        )

    @app.exception_handler(Exception)
    async def generic_handler(request: Request, exc: Exception) -> JSONResponse:
        logging.getLogger(__name__).exception("Unhandled error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"error": "internal_server_error", "detail": "An unexpected error occurred."},
        )

    return app


app = create_app()
