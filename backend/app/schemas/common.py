"""Schemas shared across the API."""

from typing import Any

from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    """Envelope returned for every error response."""

    error: ErrorBody
