"""Health and info response schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str
    timestamp: datetime
    database: Literal["not_configured", "configured"]


class InfoResponse(BaseModel):
    name: str
    version: str
    environment: str
    api_version: str
    docs_url: str | None
    openapi_url: str | None
