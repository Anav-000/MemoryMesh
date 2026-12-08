"""Structured exception types and FastAPI error handlers."""

import logging
import re
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

logger = logging.getLogger(__name__)

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class AppError(Exception):
    """Base application error rendered as structured JSON."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "application_error",
        status_code: int = 500,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details


class NotFoundError(AppError):
    """Raised when a referenced resource does not exist."""

    def __init__(
        self, message: str, *, code: str = "not_found", details: Any = None
    ) -> None:
        super().__init__(message, code=code, status_code=404, details=details)


class ConflictError(AppError):
    """Raised when a request conflicts with existing state or idempotency."""

    def __init__(
        self, message: str, *, code: str = "conflict", details: Any = None
    ) -> None:
        super().__init__(message, code=code, status_code=409, details=details)


class BadRequestError(AppError):
    """Raised when a request fails domain validation."""

    def __init__(
        self, message: str, *, code: str = "bad_request", details: Any = None
    ) -> None:
        super().__init__(message, code=code, status_code=400, details=details)


class ServiceUnavailableError(AppError):
    """Raised when required local AI models or dependencies are unavailable."""

    def __init__(
        self, message: str, *, code: str = "service_unavailable", details: Any = None
    ) -> None:
        super().__init__(message, code=code, status_code=503, details=details)


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Attach a validated or freshly generated X-Request-ID to every request."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        request_id = (
            incoming_id if _REQUEST_ID_PATTERN.match(incoming_id) else str(uuid4())
        )
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


def _get_request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _error_payload(
    *,
    code: str,
    message: str,
    details: Any = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": request_id,
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Register structured JSON exception handlers on the FastAPI instance."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(
                code=exc.code,
                message=exc.message,
                details=exc.details,
                request_id=_get_request_id(request),
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = f"http_{exc.status_code}"
        message = exc.detail if isinstance(exc.detail, str) else "HTTP request error"
        details = None if isinstance(exc.detail, str) else exc.detail
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(
                code=code,
                message=message,
                details=details,
                request_id=_get_request_id(request),
            ),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_error_payload(
                code="validation_error",
                message="Request validation failed.",
                details=jsonable_encoder(exc.errors()),
                request_id=_get_request_id(request),
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception("Unhandled server exception", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=_error_payload(
                code="internal_server_error",
                message="An unexpected internal server error occurred.",
                details=None,
                request_id=_get_request_id(request),
            ),
        )
