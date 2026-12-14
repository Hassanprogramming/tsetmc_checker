"""Versioned API composition."""

from django.conf import settings
from ninja import NinjaAPI

from api.errors import register_error_handlers
from api.health import router as health_router

api = NinjaAPI(
    title="Arman Sarmaye API",
    version="1.0.0",
    docs_url="/docs" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)
register_error_handlers(api)
api.add_router("", health_router)
