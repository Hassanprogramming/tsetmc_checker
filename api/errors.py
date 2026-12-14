"""Uniform API errors without exception messages or request payloads."""

import structlog
from django.http import HttpRequest, HttpResponse, JsonResponse
from ninja import NinjaAPI
from ninja.errors import HttpError, ValidationError
from structlog.contextvars import get_contextvars

from core.domain.errors import (
    CacheUnavailable,
    DomainError,
    DomainValidationError,
    EntityConflict,
    EntityNotFound,
    ProviderError,
    ServiceUnavailable,
    Unauthorized,
)

logger = structlog.stdlib.get_logger(__name__)


def error_response(status: int, code: str, message: str) -> HttpResponse:
    return JsonResponse(
        {
            "error": {
                "code": code,
                "message": message,
                "request_id": get_contextvars().get("request_id"),
            }
        },
        status=status,
    )


def register_error_handlers(api: NinjaAPI) -> None:
    @api.exception_handler(ValidationError)
    def validation_error(request: HttpRequest, exc: ValidationError) -> HttpResponse:
        return error_response(422, "validation_error", "Invalid request")

    @api.exception_handler(HttpError)
    def http_error(request: HttpRequest, exc: HttpError) -> HttpResponse:
        code = "unauthorized" if exc.status_code == 401 else "http_error"
        return error_response(exc.status_code, code, "Request could not be completed")

    @api.exception_handler(DomainError)
    def domain_error(request: HttpRequest, exc: DomainError) -> HttpResponse:
        if isinstance(exc, Unauthorized):
            return error_response(401, "unauthorized", "Authentication required")
        if isinstance(exc, EntityNotFound):
            return error_response(404, "not_found", "Resource not found")
        if isinstance(exc, DomainValidationError):
            return error_response(422, "validation_error", "Invalid request")
        if isinstance(exc, EntityConflict):
            return error_response(409, "conflict", "Resource already exists")
        if isinstance(exc, (ServiceUnavailable, CacheUnavailable, ProviderError)):
            return error_response(503, "service_unavailable", "Service temporarily unavailable")
        return error_response(500, "internal_error", "Internal server error")

    @api.exception_handler(Exception)
    def internal_error(request: HttpRequest, exc: Exception) -> HttpResponse:
        logger.error("api_unhandled_exception", exception_type=type(exc).__name__)
        return error_response(500, "internal_error", "Internal server error")


def not_found(request: HttpRequest, exception: Exception) -> HttpResponse:
    return error_response(404, "not_found", "Resource not found")


def server_error(request: HttpRequest) -> HttpResponse:
    return error_response(500, "internal_error", "Internal server error")


def bad_request(request: HttpRequest, exception: Exception) -> HttpResponse:
    return error_response(400, "bad_request", "Invalid request")


def forbidden(request: HttpRequest, exception: Exception) -> HttpResponse:
    return error_response(403, "forbidden", "Permission denied")


def csrf_failure(request: HttpRequest, reason: str = "") -> HttpResponse:
    return error_response(403, "forbidden", "Permission denied")
