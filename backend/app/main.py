"""FastAPI application factory."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints import playground
from app.api.v1.endpoints.health import build_health
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.schemas.health import HealthResponse
from app.services.chat.engine import build_engine

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
    )
    # Tests and callers passing explicit settings get them injected consistently.
    app.dependency_overrides[get_settings] = lambda: settings

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"] if settings.playground_available else ["GET"],
            allow_headers=["*"],
        )

    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")
    if settings.playground_available:
        app.state.llm_engine = build_engine(settings)
        app.include_router(playground.router, prefix="/api/v1")

    @app.get("/health", response_model=HealthResponse, tags=["system"], summary="Service health")
    async def root_health() -> HealthResponse:
        return build_health(settings)

    logger.info(
        "Application created",
        extra={"environment": settings.environment, "version": settings.app_version},
    )
    return app


app = create_app()
