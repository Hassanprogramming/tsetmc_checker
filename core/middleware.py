"""Async request correlation with context-local isolation."""

import re
from collections.abc import Awaitable, Callable
from time import perf_counter
from uuid import uuid4

import structlog
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils.decorators import async_only_middleware

logger = structlog.stdlib.get_logger(__name__)
REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,128}\Z")


@async_only_middleware
def RequestContextMiddleware(
    get_response: Callable[[HttpRequest], Awaitable[HttpResponse]],
) -> Callable[[HttpRequest], Awaitable[HttpResponse]]:
    async def middleware(request: HttpRequest) -> HttpResponse:
        supplied = request.headers.get("X-Request-ID", "")
        request_id = supplied if REQUEST_ID.fullmatch(supplied) else uuid4().hex
        tokens = structlog.contextvars.bind_contextvars(request_id=request_id)
        started = perf_counter()
        try:
            response = await get_response(request)
            if response.status_code == 405:
                allowed = response.headers.get("Allow")
                response = JsonResponse(
                    {
                        "error": {
                            "code": "method_not_allowed",
                            "message": "Method not allowed",
                            "request_id": request_id,
                        }
                    },
                    status=405,
                )
                if allowed:
                    response["Allow"] = allowed
            response["X-Request-ID"] = request_id
            await logger.ainfo(
                "http_request_completed",
                method=request.method,
                status_code=response.status_code,
                duration_ms=round((perf_counter() - started) * 1000, 3),
            )
            return response
        finally:
            structlog.contextvars.reset_contextvars(**tokens)

    return middleware
