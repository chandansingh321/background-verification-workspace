"""Shared Pydantic response schemas."""

from typing import Any

from pydantic import BaseModel, Field


class MessageResponse(BaseModel):
    """Generic status/message response."""

    status: str = "success"
    message: str


class HealthResponse(BaseModel):
    """Application health check payload."""

    status: str
    database: str
    environment: str
    storage_backend: str = "local"


class ErrorResponse(BaseModel):
    """Sanitized error payload returned by global exception handlers."""

    error_code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
