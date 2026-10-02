"""Schemas for the health check endpoint."""

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Response body for GET /api/v1/health."""

    status: str = Field(default="ok", description="Overall API status.")
    service: str = Field(description="Name of the running service.")
    environment: str = Field(description="Deployment environment (e.g. development).")
    version: str = Field(default="0.1.0", description="API version.")
