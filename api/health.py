"""Public liveness/readiness endpoint, with no dependency details exposed."""

from typing import Literal

from django.http import HttpRequest
from ninja import Router, Schema, Status

from core.container import build_health_check

router = Router(tags=["health"])


class DependencyStatus(Schema):
    database: Literal["ok", "error"]
    redis: Literal["ok", "error"]


class HealthResponse(Schema):
    status: Literal["ok", "degraded"]
    alive: bool
    ready: bool
    checks: DependencyStatus


@router.get("/health", response={200: HealthResponse, 503: HealthResponse}, auth=None)
async def health(request: HttpRequest) -> Status[HealthResponse]:
    report = await build_health_check().execute()
    return Status(
        200 if report.ready else 503,
        HealthResponse(
            status="ok" if report.ready else "degraded",
            alive=True,
            ready=report.ready,
            checks=DependencyStatus(
                database="ok" if report.database else "error",
                redis="ok" if report.redis else "error",
            ),
        ),
    )
