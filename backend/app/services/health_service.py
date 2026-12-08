"""Health and readiness service checks."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import check_database_connectivity
from app.schemas.health import (
    DatabaseCheckResult,
    HealthResponse,
    ReadinessChecks,
    ReadinessResponse,
)

CURRENT_PHASE = "phase-7-release-v1"


def build_health_response(settings: Settings) -> HealthResponse:
    """Return process-level liveness metadata."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        phase=CURRENT_PHASE,
        timestamp=datetime.now(UTC),
    )


def build_readiness_response(settings: Settings, db: Session) -> ReadinessResponse:
    """Probe real database connectivity and return readiness status."""
    db_result = check_database_connectivity(db)
    db_schema = DatabaseCheckResult(
        status="connected" if db_result.connected else "error",
        dialect=db_result.dialect,
        latency_ms=db_result.latency_ms,
        error=db_result.error,
    )
    return ReadinessResponse(
        status="ready" if db_result.connected else "not_ready",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        phase=CURRENT_PHASE,
        timestamp=datetime.now(UTC),
        checks=ReadinessChecks(database=db_schema),
    )
