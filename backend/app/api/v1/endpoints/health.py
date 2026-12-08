"""Health and info endpoints. These must never depend on external services."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.health import HealthResponse, InfoResponse

router = APIRouter()
SettingsDep = Annotated[Settings, Depends(get_settings)]


def build_health(settings: Settings) -> HealthResponse:
    """Liveness-style status. Reports whether a database is configured, not whether it is up."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(UTC),
        database="configured" if settings.database_url else "not_configured",
    )


@router.get("/health", response_model=HealthResponse, summary="Service health")
async def health(settings: SettingsDep) -> HealthResponse:
    return build_health(settings)


@router.get("/info", response_model=InfoResponse, summary="Application information")
async def info(settings: SettingsDep) -> InfoResponse:
    return InfoResponse(
        name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        api_version="v1",
        docs_url="/docs",
        openapi_url="/openapi.json",
    )
