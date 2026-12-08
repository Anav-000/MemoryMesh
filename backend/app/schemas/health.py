"""Pydantic schemas for health, readiness, and structured error responses."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Structured error body."""

    code: str = Field(..., examples=["validation_error"])
    message: str = Field(..., examples=["Request validation failed."])
    details: Any = None
    request_id: str | None = Field(default=None, examples=["7f1f0c44-9a4e-4d58-b7bb-2d73f3d3e4a1"])


class ErrorResponse(BaseModel):
    """Standard error envelope returned across all API error responses."""

    error: ErrorDetail


class HealthResponse(BaseModel):
    """Liveness response indicating the FastAPI process is running."""

    status: Literal["ok"] = "ok"
    service: str = Field(..., examples=["MemoryMesh"])
    version: str = Field(..., examples=["0.1.0"])
    environment: str = Field(..., examples=["development"])
    phase: str = Field(default="phase-0-foundation", examples=["phase-0-foundation"])
    timestamp: datetime


class DatabaseCheckResult(BaseModel):
    """Live database connectivity probe status."""

    status: Literal["connected", "error"]
    dialect: str = Field(..., examples=["sqlite"])
    latency_ms: float | None = Field(default=None, examples=[0.42])
    error: str | None = None


class ReadinessChecks(BaseModel):
    """Dependency checks evaluated during readiness probing."""

    database: DatabaseCheckResult


class ReadinessResponse(BaseModel):
    """Readiness response verifying downstream dependencies are operational."""

    status: Literal["ready", "not_ready"]
    service: str = Field(..., examples=["MemoryMesh"])
    version: str = Field(..., examples=["0.1.0"])
    environment: str = Field(..., examples=["development"])
    phase: str = Field(default="phase-0-foundation", examples=["phase-0-foundation"])
    timestamp: datetime
    checks: ReadinessChecks
