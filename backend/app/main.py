"""FastAPI application factory and ASGI entrypoint for MemoryMesh."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_v1_router
from app.core.config import Settings, ensure_sqlite_directory, get_settings
from app.core.exceptions import RequestIDMiddleware, register_exception_handlers
from app.core.logging import configure_logging
from app.schemas.health import ErrorResponse
from app.services.ai.model_registry import ModelRegistry


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the MemoryMesh FastAPI application."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)
    ensure_sqlite_directory(resolved_settings.database_url)

    app = FastAPI(
        title=f"{resolved_settings.app_name} API",
        version=resolved_settings.app_version,
        description=(
            "Conflict-aware long-term AI memory infrastructure platform. "
            "Phase 0 provides the core service foundation, configuration, "
            "SQLite/Alembic persistence wiring, structured errors, and health probes."
        ),
        openapi_url=f"{resolved_settings.api_v1_prefix}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        responses={
            422: {"model": ErrorResponse, "description": "Validation Error"},
            500: {"model": ErrorResponse, "description": "Internal Server Error"},
        },
    )
    app.state.settings = resolved_settings
    app.state.model_registry = ModelRegistry(resolved_settings)

    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    )

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=resolved_settings.api_v1_prefix)

    return app


app = create_app()
