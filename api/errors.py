"""Uniform API errors without exception messages or request payloads."""

import structlog
from django.http import HttpRequest, HttpResponse, JsonResponse
from ninja import NinjaAPI
from ninja.errors import HttpError, ValidationError
from structlog.contextvars import get_contextvars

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
        return error_response(exc.status_code, "http_error", "Request could not be completed")

    @api.exception_handler(Exception)
    def internal_error(request: HttpRequest, exc: Exception) -> HttpResponse:
        logger.error("api_unhandled_exception", exception_type=type(exc).__name__)
        return error_response(500, "internal_error", "Internal server error")


def not_found(request: HttpRequest, exception: Exception) -> HttpResponse:
    return error_response(404, "not_found", "Resource not found")


def server_error(request: HttpRequest) -> HttpResponse:
    return error_response(500, "internal_error", "Internal server error")
