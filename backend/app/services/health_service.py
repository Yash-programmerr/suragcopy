"""
Health service.

Demonstrates the intended service-layer pattern: API routes stay thin
and delegate to services, which in turn may call repositories. Future
services (AnalysisService, JobService, ReviewService, ExportService,
ProvenanceService, ...) should follow this same shape.
"""

from app.core.config import Settings, get_settings
from app.schemas.health import HealthResponse


class HealthService:
    """Business logic for reporting service health."""

    def __init__(self, settings: Settings | None = None):
        self._settings = settings or get_settings()

    def get_health(self) -> HealthResponse:
        return HealthResponse(
            status="ok",
            service=self._settings.app_name,
            environment=self._settings.environment,
            version=self._settings.app_version,
        )
