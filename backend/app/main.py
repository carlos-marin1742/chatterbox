"""FastAPI application factory."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints import image_playground, playground
from app.api.v1.endpoints.health import build_health
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.providers.image.registry import build_registry
from app.schemas.health import HealthResponse
from app.services.chat.engine import build_engine
from app.services.images.engine import ImageEngine
from app.services.images.jobs import ImageJobManager
from app.services.images.storage import LocalMediaStorage

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if not settings.image_playground_available:
            yield
            return
        storage = LocalMediaStorage(settings)
        engine = ImageEngine(settings, build_registry(settings), storage)
        jobs = ImageJobManager(settings, engine, storage)
        await storage.start()
        app.state.image_storage = storage
        app.state.image_engine = engine
        app.state.image_jobs = jobs
        try:
            yield
        finally:
            await jobs.close()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan,
    )
    # Tests and callers passing explicit settings get them injected consistently.
    app.dependency_overrides[get_settings] = lambda: settings

    if settings.cors_origins:
        methods = ["GET"]
        if settings.playground_available or settings.image_playground_available:
            methods.append("POST")
        if settings.image_playground_available:
            methods.append("DELETE")
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=methods,
            allow_headers=["*"],
        )

    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")
    if settings.playground_available:
        app.state.llm_engine = build_engine(settings)
        app.include_router(playground.router, prefix="/api/v1")
    if settings.image_playground_available:
        app.middleware("http")(image_playground.image_response_headers)
        app.include_router(image_playground.router, prefix="/api/v1")

    @app.get("/health", response_model=HealthResponse, tags=["system"], summary="Service health")
    async def root_health() -> HealthResponse:
        return build_health(settings)

    logger.info(
        "Application created",
        extra={"environment": settings.environment, "version": settings.app_version},
    )
    return app


app = create_app()
