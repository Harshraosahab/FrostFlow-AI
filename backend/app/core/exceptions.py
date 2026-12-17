"""Centralized exception types and FastAPI error handlers."""

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.error import ErrorResponse

logger = logging.getLogger(__name__)


class AppException(Exception):
    """Domain-level exception mapped to a structured HTTP error response."""

    def __init__(
        self,
        detail: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        error_code: str = "application_error",
    ) -> None:
        self.detail = detail
        self.status_code = status_code
        self.error_code = error_code
        super().__init__(detail)


def _error_response(status_code: int, detail: str, error_code: str) -> JSONResponse:
    """Build a consistent JSON error payload."""
    payload = ErrorResponse(detail=detail, error_code=error_code)
    return JSONResponse(status_code=status_code, content=payload.model_dump())


async def _handle_app_exception(_request: Request, exc: AppException) -> JSONResponse:
    return _error_response(exc.status_code, exc.detail, exc.error_code)


async def _handle_http_exception(
    _request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) else "HTTP request error"
    return _error_response(exc.status_code, detail, f"http_{exc.status_code}")


async def _handle_validation_exception(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    errors = exc.errors()
    logger.debug("Request validation failed: %s", errors)
    summary = "Request validation failed."
    if errors:
        first = errors[0]
        location = ".".join(str(part) for part in first.get("loc", []) if part != "body")
        message = first.get("msg", "Invalid input.")
        summary = f"{location}: {message}" if location else message

    return _error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        summary,
        "validation_error",
    )


async def _handle_unexpected_exception(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server exception: %s", exc)
    return _error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "An unexpected internal error occurred.",
        "internal_server_error",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach structured exception handlers to the FastAPI application."""
    app.add_exception_handler(AppException, _handle_app_exception)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(RequestValidationError, _handle_validation_exception)
    app.add_exception_handler(Exception, _handle_unexpected_exception)
