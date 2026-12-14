from collections.abc import Callable
from functools import wraps
from typing import Any

from asgiref.sync import sync_to_async
from django.http import HttpRequest, HttpResponse
from ninja.security import HttpBearer

from core.container import build_authentication
from core.domain.errors import ServiceUnavailable, Unauthorized
from identity.domain.entities import User


class AsyncJWTAuth(HttpBearer):
    async def __call__(self, request: HttpRequest) -> User | None:
        parts = request.headers.get("Authorization", "").split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None
        return await self.authenticate(request, parts[1])

    async def authenticate(self, request: HttpRequest, token: str) -> User:
        return await build_authentication().authenticate(token)


def protect_docs(view: Callable[..., HttpResponse]) -> Callable[..., Any]:
    @wraps(view)
    async def protected(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        from api.errors import error_response

        header = request.headers.get("Authorization", "")
        try:
            scheme, token = header.split(" ", 1)
            if scheme.lower() != "bearer":
                raise Unauthorized()
            await build_authentication().authenticate(token)
        except (ValueError, Unauthorized):
            return error_response(401, "unauthorized", "Authentication required")
        except ServiceUnavailable:
            return error_response(503, "service_unavailable", "Service temporarily unavailable")
        return await sync_to_async(view, thread_sensitive=True)(request, *args, **kwargs)

    return protected
