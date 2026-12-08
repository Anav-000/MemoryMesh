"""Health and readiness endpoints for MemoryMesh API v1."""

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.health import ErrorResponse, HealthResponse, ReadinessResponse
from app.services.health_service import build_health_response, build_readiness_response

router = APIRouter(tags=["System"])


def _resolve_settings(request: Request) -> Settings:
    """Resolve app-scoped settings when initialized via create_app."""
    app_settings = getattr(request.app.state, "settings", None)
    return app_settings if isinstance(app_settings, Settings) else get_settings()


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Process liveness probe",
    description="Returns service metadata confirming the FastAPI process is responsive.",
)
def get_health(
    request: Request,
    settings: Settings = Depends(_resolve_settings),
) -> HealthResponse:
    """Return process-level liveness status."""
    return build_health_response(settings)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ReadinessResponse | ErrorResponse,
            "description": "Database connectivity check failed.",
        }
    },
    summary="Service readiness probe",
    description="Verifies live SQLite/SQLAlchemy database connectivity before serving traffic.",
)
def get_ready(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(_resolve_settings),
) -> ReadinessResponse:
    """Return readiness status backed by a live database query."""
    readiness = build_readiness_response(settings, db)
    if readiness.status != "ready":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return readiness
