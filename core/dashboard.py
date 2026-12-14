"""Market operations dashboard."""

from pathlib import Path

from django.http import FileResponse, HttpRequest
from django.views.decorators.http import require_safe


DASHBOARD_PATH = (
    Path(__file__).resolve().parent
    / "templates"
    / "dashboard"
    / "index.html"
)


@require_safe
def dashboard(request: HttpRequest) -> FileResponse:
    response = FileResponse(
        DASHBOARD_PATH.open("rb"),
        content_type="text/html; charset=utf-8",
    )

    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Referrer-Policy"] = "no-referrer"

    return response