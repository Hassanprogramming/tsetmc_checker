import asyncio
from unittest.mock import patch

import pytest
from django.http import HttpRequest, HttpResponse
from django.test import AsyncClient, RequestFactory
from structlog.contextvars import get_contextvars

from core.application.health import CheckHealth
from core.middleware import RequestContextMiddleware
from tests.test_health import Probe


@pytest.mark.parametrize("supplied", ["", "contains spaces", "x" * 129])
async def test_invalid_request_id_is_replaced(async_client: AsyncClient, supplied: str) -> None:
    with patch("api.health.build_health_check", return_value=CheckHealth(Probe(), Probe(), 1)):
        response = await async_client.get("/api/v1/health", headers={"X-Request-ID": supplied})
    assert len(response["X-Request-ID"]) == 32
    assert response["X-Request-ID"] != supplied


async def test_request_context_is_isolated_across_concurrent_requests() -> None:
    observed: dict[str, str] = {}

    async def handler(request: HttpRequest) -> HttpResponse:
        await asyncio.sleep(0)
        observed[request.headers["X-Request-ID"]] = get_contextvars()["request_id"]
        return HttpResponse()

    middleware = RequestContextMiddleware(handler)
    requests = [
        RequestFactory().get("/", headers={"X-Request-ID": value}) for value in ("one", "two")
    ]
    await asyncio.gather(*(middleware(request) for request in requests))
    assert observed == {"one": "one", "two": "two"}
    assert "request_id" not in get_contextvars()


async def test_request_context_is_cleaned_after_exception() -> None:
    async def handler(request: HttpRequest) -> HttpResponse:
        raise RuntimeError("failed")

    with pytest.raises(RuntimeError, match="failed"):
        await RequestContextMiddleware(handler)(RequestFactory().get("/"))
    assert "request_id" not in get_contextvars()


async def test_unknown_url_has_error_envelope(async_client: AsyncClient) -> None:
    response = await async_client.get("/api/v1/missing", headers={"X-Request-ID": "missing-id"})
    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "Resource not found",
            "request_id": "missing-id",
        }
    }


async def test_docs_disabled_outside_development(async_client: AsyncClient) -> None:
    assert (await async_client.get("/api/v1/docs")).status_code == 404
    assert (await async_client.get("/api/v1/openapi.json")).status_code == 404
